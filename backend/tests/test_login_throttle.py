from datetime import timedelta
from unittest.mock import patch

import pytest
from accounts.models import ActionToken
from django.utils import timezone
from rest_framework.test import APIClient

pytestmark = [pytest.mark.django_db, pytest.mark.real_guard]


def challenge(client, purpose):
    with patch("accounts.protection.secrets.choice", return_value="A"):
        data = client.get("/api/v1/auth/captcha/", {"purpose": purpose}).data
    return {"challenge_id": data["challenge_id"], "captcha_answer": "AAAAA"}


def test_login_recovers_after_one_minute_without_blocking_email_verification(user):
    now = timezone.now()
    user.email_verified = False
    user.save()
    token = ActionToken.issue(user, "verify")
    c = APIClient()
    credentials = {"email": user.email, "password": "validPass-2843!"}
    with patch("accounts.protection.timezone.now", return_value=now):
        for _ in range(10):
            assert (
                c.post("/api/v1/auth/login/", {**credentials, **challenge(c, "login")}).status_code
                == 400
            )
        limited = c.post("/api/v1/auth/login/", credentials)
        assert limited.status_code == 429 and int(limited["Retry-After"]) == 60
        assert c.post("/api/v1/auth/verify/", {"token": token}).status_code == 200
    with patch("accounts.protection.timezone.now", return_value=now + timedelta(seconds=59)):
        assert c.post("/api/v1/auth/login/", credentials).status_code == 429
    with patch("accounts.protection.timezone.now", return_value=now + timedelta(seconds=61)):
        assert (
            c.post("/api/v1/auth/login/", {**credentials, **challenge(c, "login")}).status_code
            == 200
        )


def test_email_request_limit_does_not_block_login(user):
    c = APIClient()
    payload = {"email": "absent@example.test"}
    assert c.post("/api/v1/auth/resend/", {**payload, **challenge(c, "resend")}).status_code == 202
    assert c.post("/api/v1/auth/resend/", {**payload, **challenge(c, "resend")}).status_code == 429
    assert (
        c.post(
            "/api/v1/auth/login/", {"email": user.email, "password": "validPass-2843!"}
        ).status_code
        == 200
    )
