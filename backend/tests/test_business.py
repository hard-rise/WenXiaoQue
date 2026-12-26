from unittest.mock import patch

import pytest
from accounts.models import User
from core.models import APICall, BudgetMonth, Delivery, Favorite, Run, Subscription
from core.services.ai import BudgetStopped, complete, reserve
from core.services.jobs import enqueue, process_one, schedule_tick
from core.services.mail import deliver_issue
from django.core import signing
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db


def test_subscription_and_favorite_ownership(member, topic, issue):
    user = member
    c = APIClient()
    c.force_login(user)
    assert c.post("/api/v1/me/subscriptions/", {"topic": topic.pk}).status_code == 201
    assert c.post("/api/v1/me/subscriptions/", {"topic": topic.pk}).status_code == 201
    assert Subscription.objects.count() == 1
    item = issue.items.get()
    assert c.post("/api/v1/me/favorites/", {"item": item.pk}).status_code == 201
    assert c.post("/api/v1/me/favorites/", {"item": item.pk}).status_code == 201
    favorite = Favorite.objects.get()
    other = User.objects.create_user("other@example.test", "OtherPass-9834!", email_verified=True)
    other.member_until = member.member_until
    other.save(update_fields=["member_until"])
    c.force_login(other)
    assert c.get("/api/v1/me/favorites/").json()["count"] == 0
    assert c.delete(f"/api/v1/me/favorites/{favorite.pk}/").status_code == 404


def test_public_cannot_see_draft(issue):
    c = APIClient()
    assert c.get(f"/api/v1/issues/{issue.pk}/").status_code == 200
    issue.status = "draft"
    issue.save()
    assert c.get(f"/api/v1/issues/{issue.pk}/").status_code == 404


def test_mail_simulation_not_sent_and_repeat_safe(issue, user):
    Subscription.objects.create(user=user, topic=issue.topic)
    Delivery.objects.create(user=user, issue=issue)
    result = deliver_issue(issue.pk)
    assert result["simulated"] == 1
    assert Delivery.objects.get().sent_at is None
    assert deliver_issue(issue.pk)["simulated"] == 0


def test_uncertain_mail_does_not_retry(issue, user):
    Subscription.objects.create(user=user, topic=issue.topic)
    Delivery.objects.create(user=user, issue=issue)
    with patch("core.services.mail.EmailMessage.send", side_effect=TimeoutError()):
        assert deliver_issue(issue.pk)["unknown"] == 1
    with patch("core.services.mail.EmailMessage.send") as sender:
        deliver_issue(issue.pk)
        sender.assert_not_called()


def test_unsubscribe_scanner_get_no_effect(issue, user):
    sub = Subscription.objects.create(user=user, topic=issue.topic)
    token = signing.dumps({"id": sub.pk, "key": str(sub.unsubscribe_key)}, salt="unsubscribe")
    c = APIClient()
    assert c.get("/api/v1/unsubscribe/", {"token": token}).status_code == 405
    sub.refresh_from_db()
    assert sub.active
    assert c.post("/api/v1/unsubscribe/", {"token": token}).status_code == 200
    assert deliver_issue(issue.pk)["simulated"] == 0


def test_queue_idempotence_and_worker_failure():
    a = enqueue("collect")
    b = enqueue("collect")
    assert a.pk == b.pk
    with patch("core.services.collection.collect_all", side_effect=RuntimeError("private error")):
        assert process_one()
    a.refresh_from_db()
    assert a.status == "failed" and a.active_key is None and a.error == "RuntimeError"
    assert enqueue("collect").pk != a.pk


def test_worker_recovers_interrupted_mail(issue, user):
    Run.objects.filter(status="queued").update(status="succeeded", active_key=None)
    interrupted = Run.objects.create(kind="analyze", status="running", active_key="old")
    d = Delivery.objects.create(issue=issue, user=user, status="sending")
    process_one()
    interrupted.refresh_from_db()
    assert interrupted.status == "interrupted"
    d.refresh_from_db()
    assert d.status == "unknown"


def test_scheduler_does_not_publish(topic, settings):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    settings.SCHEDULER_ENABLED = True
    when = datetime(2026, 10, 12, 9, 0, tzinfo=ZoneInfo("Asia/Shanghai"))
    schedule_tick(when)
    schedule_tick(when)
    assert Run.objects.count() == 2
    assert set(Run.objects.values_list("kind", flat=True)) == {"collect", "generate"}


def configured_ai(settings):
    from decimal import Decimal

    settings.AI_ENABLED = True
    settings.AI_API_KEY = "test-only"
    settings.AI_INPUT_PRICE = Decimal("0.15")
    settings.AI_OUTPUT_PRICE = Decimal("1.5")
    return Run.objects.create(kind="analyze")


def test_budget_stop_before_request(settings):
    from decimal import Decimal

    run = configured_ai(settings)
    settings.AI_MONTH_BUDGET = Decimal("0.000001")
    with pytest.raises(BudgetStopped):
        reserve(run, "test", "s", "u")
    assert APICall.objects.count() == 0


def test_daily_limit_counts_unknown(settings):
    run = configured_ai(settings)
    settings.AI_DAILY_REQUESTS = 1
    call = reserve(run, "test", "s", "u")
    call.status = "unknown"
    call.save()
    with pytest.raises(BudgetStopped):
        reserve(run, "test", "s", "u")


def test_unknown_usage_keeps_reservation(settings):
    run = configured_ai(settings)
    with patch("core.services.ai.httpx.Client") as client:
        response = client.return_value.__enter__.return_value.post.return_value
        response.json.return_value = {"choices": [{"message": {"content": "{}"}}]}
        assert complete(run, "test", "s", "u") == "{}"
    call = APICall.objects.get()
    assert (
        call.status == "unknown"
        and call.input_tokens is None
        and call.accounted_cost == call.reserved_cost
    )
    assert BudgetMonth.objects.get().spent == call.reserved_cost


def test_real_usage_settles_budget(settings):
    run = configured_ai(settings)
    with patch("core.services.ai.httpx.Client") as client:
        response = client.return_value.__enter__.return_value.post.return_value
        response.json.return_value = {
            "usage": {"prompt_tokens": 100, "completion_tokens": 50},
            "choices": [{"message": {"content": "{}"}}],
        }
        complete(run, "test", "s", "u")
    call = APICall.objects.get()
    assert (
        call.status == "succeeded"
        and call.input_tokens == 100
        and call.accounted_cost < call.reserved_cost
    )
    assert BudgetMonth.objects.get().spent == call.accounted_cost
