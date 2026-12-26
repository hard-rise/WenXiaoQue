import pytest
from accounts.models import ActionToken
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db


def test_confirmation_accepts_old_browser_empty_password_without_changing_password(user):
    user.email_verified = False
    user.save(update_fields=["email_verified"])
    original_password = user.password
    token = ActionToken.issue(user, "verify")
    client = APIClient()
    response = client.post("/api/v1/auth/verify/", {"token": token, "password": ""})
    assert response.status_code == 200
    user.refresh_from_db()
    assert user.email_verified and user.password == original_password
    assert client.post("/api/v1/auth/verify/", {"token": token}).status_code == 400


@pytest.mark.parametrize("payload", [{}, {"password": ""}])
def test_password_reset_requires_new_password_and_preserves_token_on_error(user, payload):
    token = ActionToken.issue(user, "reset")
    original_password = user.password
    client = APIClient()
    response = client.post("/api/v1/auth/password-reset/confirm/", {"token": token, **payload})
    assert response.status_code == 400
    user.refresh_from_db()
    assert user.password == original_password
    assert ActionToken.objects.get(user=user, purpose="reset").used_at is None


def test_email_confirmation_cannot_consume_password_reset_token(user):
    token = ActionToken.issue(user, "reset")
    assert APIClient().post("/api/v1/auth/verify/", {"token": token}).status_code == 400
    assert ActionToken.objects.get(user=user, purpose="reset").used_at is None
