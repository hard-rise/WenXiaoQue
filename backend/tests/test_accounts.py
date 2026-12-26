import re

import pytest
from accounts.models import ActionToken, User
from django.core import mail
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db


def token_from_mail():
    return re.search(r"#token=([^\s]+)", mail.outbox[-1].body).group(1)


def test_registration_verification_login_reset():
    c = APIClient()
    payload = {"email": "New@Example.test", "password": "StrongTest-3497!"}
    assert c.post("/api/v1/auth/register/", payload).status_code == 202
    assert User.objects.get(email="new@example.test").check_password(payload["password"])
    assert c.post("/api/v1/auth/login/", payload).status_code == 400
    token = token_from_mail()
    assert not ActionToken.objects.filter(digest=token).exists()
    assert c.post("/api/v1/auth/verify/", {"token": token}).status_code == 200
    assert c.post("/api/v1/auth/verify/", {"token": token}).status_code == 400
    assert c.post("/api/v1/auth/login/", payload).status_code == 200
    assert c.get("/api/v1/auth/me/").json()["email"] == "new@example.test"
    assert c.post("/api/v1/auth/password-reset/", {"email": payload["email"]}).status_code == 202
    reset = token_from_mail()
    assert (
        c.post(
            "/api/v1/auth/password-reset/confirm/",
            {"token": reset, "password": "ChangedPass-9032!"},
        ).status_code
        == 200
    )
    assert c.post("/api/v1/auth/login/", payload).status_code == 400
    payload["password"] = "ChangedPass-9032!"
    assert c.post("/api/v1/auth/login/", payload).status_code == 200


def test_csrf_is_required_even_anonymous():
    c = APIClient(enforce_csrf_checks=True)
    payload = {"email": "a@example.test", "password": "StrongPass-9384!"}
    assert c.post("/api/v1/auth/register/", payload).status_code == 403
    token = c.get("/api/v1/auth/csrf/").json()["csrfToken"]
    assert c.post("/api/v1/auth/register/", payload, HTTP_X_CSRFTOKEN=token).status_code == 202


def test_expired_token_rejected():
    from datetime import timedelta

    from django.utils import timezone

    u = User.objects.create_user("expired@example.test", "StrongPass-9384!")
    token = ActionToken.issue(u, "verify")
    ActionToken.objects.filter(user=u).update(expires_at=timezone.now() - timedelta(seconds=1))
    assert APIClient().post("/api/v1/auth/verify/", {"token": token}).status_code == 400


def test_duplicate_email_normalized():
    c = APIClient()
    data = {"email": "AA@example.test", "password": "StrongPass-9384!"}
    assert c.post("/api/v1/auth/register/", data).status_code == 202
    data["email"] = "aa@EXAMPLE.test"
    assert c.post("/api/v1/auth/register/", data).status_code == 202
    assert User.objects.count() == 1


def test_reader_cannot_promote_self_or_access_admin(user):
    c = APIClient()
    c.force_login(user)
    assert c.get("/api/v1/admin/articles/").status_code == 403
    assert (
        c.patch(
            "/api/v1/auth/me/", {"is_staff": True, "email": "hijack@example.test"}, format="json"
        ).status_code
        == 200
    )
    user.refresh_from_db()
    assert not user.is_staff and user.email == "reader@example.test"
