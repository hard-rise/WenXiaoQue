from io import StringIO
from unittest.mock import patch

import pytest
from accounts.api import send_action
from accounts.mail_policy import outbound_recipient_error
from accounts.models import ActionToken, User
from core.models import Delivery, Subscription
from core.services.mail import deliver_issue
from django.core.management import call_command
from django.core.management.base import CommandError
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    "email",
    [
        "admin@wenxiaoque.local",
        "ADMIN@WENXIAOQUE.LOCAL",
        "reader@localhost",
        "reader@example.test",
        "reader@example.invalid",
        "reader@example.com",
        "reader@sub.example.org",
        "reader@[127.0.0.1]",
        "not-an-email",
    ],
)
def test_external_delivery_blocks_placeholder_addresses(settings, email):
    settings.EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    assert outbound_recipient_error(email)


def test_real_mailbox_is_allowed_and_local_previews_keep_working(settings):
    settings.EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    assert outbound_recipient_error("reader@qq.com") is None
    assert outbound_recipient_error("reader@examplecompany.com") is None
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    assert outbound_recipient_error("admin@wenxiaoque.local") is None


def test_weekly_delivery_skips_placeholder_even_if_mail_is_reenabled(settings, user, issue):
    settings.EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    user.email = "admin@wenxiaoque.local"
    user.mail_enabled = True
    user.save()
    Subscription.objects.create(user=user, topic=issue.topic)
    # Also cover a delivery that was already queued before the fix.
    Delivery.objects.create(user=user, issue=issue)
    with patch("core.services.mail.EmailMessage.send") as sender:
        assert deliver_issue(issue.pk)["skipped"] == 1
        assert deliver_issue(issue.pk)["skipped"] == 0
    sender.assert_not_called()
    delivery = Delivery.objects.get(user=user, issue=issue)
    assert delivery.status == "skipped"
    assert delivery.error == "non_public_recipient_domain"
    assert delivery.attempts == 0
    assert delivery.sent_at is None


def test_real_mailbox_reaches_smtp_without_network_in_test(settings, user, issue):
    settings.EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    user.email = "reader@qq.com"
    user.save()
    Subscription.objects.create(user=user, topic=issue.topic)
    Delivery.objects.create(user=user, issue=issue)
    with patch("core.services.mail.EmailMessage.send", return_value=1) as sender:
        assert deliver_issue(issue.pk)["sent"] == 1
    sender.assert_called_once()


@pytest.mark.parametrize("purpose", ["verify", "reset"])
def test_placeholder_action_mail_is_not_sent_or_token_rotated(settings, user, purpose):
    settings.EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    user.email = "admin@wenxiaoque.local"
    user.save()
    ActionToken.issue(user, purpose)
    previous = ActionToken.objects.get(user=user, purpose=purpose)
    with patch("accounts.api.send_mail") as sender:
        assert send_action(user, purpose) is False
    sender.assert_not_called()
    previous.refresh_from_db()
    assert previous.used_at is None
    assert ActionToken.objects.filter(user=user, purpose=purpose).count() == 1


def test_placeholder_account_cannot_enable_real_mail(settings, user):
    settings.EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    user.email = "admin@wenxiaoque.local"
    user.mail_enabled = False
    user.save()
    client = APIClient()
    client.force_login(user)
    response = client.patch("/api/v1/auth/me/", {"mail_enabled": True}, format="json")
    assert response.status_code == 400
    user.refresh_from_db()
    assert not user.mail_enabled
    assert client.get("/api/v1/auth/me/").status_code == 200


def test_smtp_self_check_blocks_test_recipient_before_connecting(settings):
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    settings.EMAIL_HOST = "smtp.qq.com"
    settings.EMAIL_HOST_USER = "admin@wenxiaoque.local"
    settings.EMAIL_HOST_PASSWORD = "test-only-never-sent"
    settings.EMAIL_USE_TLS = False
    settings.EMAIL_USE_SSL = True
    with patch("core.management.commands.check_smtp.get_connection") as connection:
        with pytest.raises(CommandError, match="real mailbox"):
            call_command("check_smtp", send_self=True)
    connection.assert_not_called()


def test_bootstrap_local_admin_disables_mail_without_changing_password(settings, tmp_path):
    settings.DEBUG = True
    settings.RUNTIME_ROOT = tmp_path
    output = StringIO()
    call_command("bootstrap_local_admin", stdout=output)
    user = User.objects.get(email="admin@wenxiaoque.local")
    assert not user.mail_enabled
    assert user.is_staff and user.is_superuser and user.email_verified
    original_password = user.password
    user.mail_enabled = True
    user.save(update_fields=["mail_enabled"])
    call_command("bootstrap_local_admin", stdout=output)
    user.refresh_from_db()
    assert not user.mail_enabled
    assert user.password == original_password
