import logging
import smtplib
from unittest.mock import patch

import pytest
from accounts.api import send_action
from accounts.models import User
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("purpose", ["verify", "reset"])
@pytest.mark.parametrize("sent, accepted", [(0, False), (1, True), (2, False)])
def test_action_email_requires_exactly_one_accepted_message(user, purpose, sent, accepted):
    with patch("accounts.api.send_mail", return_value=sent) as sender:
        assert send_action(user, purpose) is accepted
    sender.assert_called_once()


@pytest.mark.parametrize("purpose", ["verify", "reset"])
@pytest.mark.parametrize(
    "error",
    [
        smtplib.SMTPAuthenticationError(535, b"private-authorization-code"),
        smtplib.SMTPServerDisconnected("private-server-response"),
        TimeoutError("private-network-details"),
    ],
)
def test_action_email_failure_logs_only_safe_context_and_does_not_retry(
    user, purpose, error, caplog
):
    with (
        caplog.at_level(logging.WARNING, logger="accounts.api"),
        patch("accounts.api.send_mail", side_effect=error) as sender,
    ):
        assert send_action(user, purpose) is False
    sender.assert_called_once()
    records = [record for record in caplog.records if record.name == "accounts.api"]
    assert len(records) == 1
    record = records[0]
    assert record.levelno == logging.WARNING
    assert record.getMessage() == (
        f"Action email failed: purpose={purpose} user_id={user.pk} error={type(error).__name__}"
    )
    assert record.exc_info is None
    assert record.stack_info is None
    assert user.email not in caplog.text
    assert "private-" not in caplog.text
    message_body = sender.call_args.args[1]
    assert message_body not in caplog.text
    assert message_body.split("#token=", 1)[1].split()[0] not in caplog.text


def assert_uniform_email_responses(responses):
    assert all(response.status_code == 202 for response in responses)
    first = responses[0].json()
    assert all(response.json() == first for response in responses)
    assert set(first) == {"detail"}
    assert "如" in first["detail"] and "邮箱" in first["detail"]
    for misleading_text in ("已提交", "已发送", "开发环境", "本地"):
        assert misleading_text not in first["detail"]


def test_registration_does_not_reveal_existing_account_or_mail_failure():
    client = APIClient()
    payload = {"email": "new-reader@example.test", "password": "StrongTest-3497!"}
    with patch("accounts.api.send_mail", return_value=1) as sender:
        created = client.post("/api/v1/auth/register/", payload)
    sender.assert_called_once()
    user = User.objects.get(email=payload["email"])
    saved_password = user.password

    with patch("accounts.api.send_mail") as sender:
        duplicate = client.post(
            "/api/v1/auth/register/", {**payload, "password": "DifferentTest-2908!"}
        )
    sender.assert_called_once()
    user.refresh_from_db()
    assert user.password == saved_password

    with patch("accounts.api.send_mail", side_effect=smtplib.SMTPServerDisconnected()) as sender:
        failed = client.post(
            "/api/v1/auth/register/", {**payload, "email": "second-reader@example.test"}
        )
    sender.assert_called_once()

    absent_reset = client.post("/api/v1/auth/password-reset/", {"email": "missing@example.test"})
    absent_resend = client.post("/api/v1/auth/resend/", {"email": "missing@example.test"})
    assert_uniform_email_responses([created, duplicate, failed, absent_reset, absent_resend])


@pytest.mark.parametrize("endpoint", ["password-reset", "resend"])
def test_action_response_does_not_reveal_account_eligibility_or_delivery(endpoint):
    client = APIClient()
    eligible = User.objects.create_user(
        "eligible@example.test", "StrongTest-3497!", email_verified=False
    )
    inactive = User.objects.create_user(
        "inactive@example.test", "StrongTest-3497!", is_active=False
    )
    path = f"/api/v1/auth/{endpoint}/"
    with patch("accounts.api.send_mail", return_value=1) as sender:
        accepted = client.post(path, {"email": eligible.email})
    sender.assert_called_once()
    with patch("accounts.api.send_mail", return_value=0) as sender:
        not_accepted = client.post(path, {"email": eligible.email})
    sender.assert_called_once()
    with patch("accounts.api.send_mail", side_effect=TimeoutError()) as sender:
        unknown = client.post(path, {"email": eligible.email})
    sender.assert_called_once()

    with patch("accounts.api.send_mail") as sender:
        absent = client.post(path, {"email": "missing@example.test"})
        disabled = client.post(path, {"email": inactive.email})
        responses = [accepted, not_accepted, unknown, absent, disabled]
        if endpoint == "resend":
            eligible.email_verified = True
            eligible.save(update_fields=["email_verified"])
            responses.append(client.post(path, {"email": eligible.email}))
    sender.assert_not_called()
    assert_uniform_email_responses(responses)
