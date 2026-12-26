from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from datetime import timezone as tz
from decimal import Decimal
from threading import Barrier
from unittest.mock import patch

import pytest
from core.models import APICall, BudgetMonth, BudgetWeek, Run, Topic
from core.services.ai import complete, reserve
from core.services.budgets import BudgetStopped, edition_week, settle
from django.db import close_old_connections
from django.utils import timezone

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def config(settings):
    settings.AI_ENABLED = True
    settings.AI_API_KEY = "test-only"
    settings.AI_INPUT_PRICE = Decimal("2")
    settings.AI_OUTPUT_PRICE = Decimal("8")
    settings.AI_MAX_OUTPUT_TOKENS = 16384
    settings.AI_WEEK_BUDGET = Decimal("20")
    settings.AI_MONTH_BUDGET = None
    settings.AI_DAILY_ARTICLES = 0
    settings.AI_DAILY_REQUESTS = 0


def run(topic=None, week="2026-11-16", kind="analyze"):
    return Run.objects.create(kind=kind, topic=topic, params={"week_start": week})


def test_all_topics_retry_and_dedup_share_one_week(settings):
    topics = [Topic.objects.create(slug=f"topic-{i}", name=str(i)) for i in range(5)]
    for t in topics:
        reserve(run(t), "analyze", "s", "u")
    reserve(run(topics[0], kind="generate"), "dedup", "s", "u")
    week = BudgetWeek.objects.get()
    assert APICall.objects.count() == 6
    assert week.spent == sum(APICall.objects.values_list("accounted_cost", flat=True))
    week.spent = Decimal("19.99")
    week.save()
    with patch("core.services.ai.httpx.Client") as client:
        with pytest.raises(BudgetStopped, match="WEEK_BUDGET_LIMIT"):
            complete(run(topics[1]), "analyze", "s", "u")
        client.assert_not_called()
    assert APICall.objects.count() == 6


def test_month_tracking_no_longer_blocks_new_editions():
    month = timezone.localtime().strftime("%Y-%m")
    BudgetMonth.objects.create(month=month, limit=30, spent=35)
    call = reserve(run(), "analyze", "s", "u")
    ledger = BudgetMonth.objects.get()
    assert ledger.limit is None and ledger.spent == 35 + call.reserved_cost
    reserve(run(week="2026-11-09"), "analyze", "s", "u")
    assert BudgetWeek.objects.count() == 2


def test_unknown_usage_retains_weekly_and_monthly_reservation():
    with patch("core.services.ai.httpx.Client") as client:
        response = client.return_value.__enter__.return_value.post.return_value
        response.json.return_value = {"choices": [{"message": {"content": "{}"}}]}
        complete(run(), "analyze", "s", "u")
    call = APICall.objects.get()
    assert call.status == "unknown"
    assert BudgetWeek.objects.get().spent == BudgetMonth.objects.get().spent == call.reserved_cost


def test_settlement_idempotent_and_keeps_original_week_after_date_rollover():
    call = reserve(run(), "analyze", "s", "u")
    settle(call, 500, 1000)
    settle(call, 500, 1000)
    assert BudgetWeek.objects.get().week_start.isoformat() == "2026-11-16"
    assert BudgetWeek.objects.get().spent == BudgetMonth.objects.get().spent == Decimal(".009")


def test_daily_analysis_uses_article_beijing_week(analysis):
    job = Run.objects.create(kind="analyze")
    analysis.article.effective_at = datetime(2026, 11, 22, 16, 0, tzinfo=tz.utc)
    assert edition_week(job, analysis).isoformat() == "2026-11-23"
    analysis.article.effective_at -= timedelta(seconds=1)
    assert edition_week(job, analysis).isoformat() == "2026-11-16"


@pytest.mark.django_db(transaction=True)
def test_concurrent_reservations_cannot_exceed_shared_cap(settings):
    settings.AI_WEEK_BUDGET = Decimal(".20")
    job = run()
    barrier = Barrier(2)

    def request():
        close_old_connections()
        try:
            barrier.wait(timeout=10)
            try:
                reserve(Run.objects.get(pk=job.pk), "analyze", "s", "u")
                return "reserved"
            except BudgetStopped:
                return "stopped"
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: request(), range(2)))
    assert sorted(results) == ["reserved", "stopped"]
    assert APICall.objects.count() == 1
    assert BudgetWeek.objects.get().spent <= Decimal(".20")


def test_migration_preserves_prior_unknown_costs():
    from importlib import import_module

    from django.apps import apps
    from django.db import connection

    job = run()
    APICall.objects.create(
        run=job,
        stage="analyze",
        model="old",
        status="unknown",
        reserved_cost=".12",
        accounted_cost=".12",
    )
    with connection.schema_editor() as editor:
        import_module("core.migrations.0005_weekly_budget").carry_costs(apps, editor)
    assert BudgetWeek.objects.get().spent == Decimal(".12")
    assert APICall.objects.get().budget_week_id.isoformat() == "2026-11-16"


def test_copy_rewrite_keeps_the_final_dedup_reserve():
    job = run()
    reserve(job, "analyze", "s", "u")
    week = BudgetWeek.objects.get()
    week.spent = Decimal("19")
    week.save()
    with patch("core.services.ai.httpx.Client") as client:
        with pytest.raises(BudgetStopped, match="WEEK_BUDGET_LIMIT"):
            complete(job, "rewrite", "s", "u")
        client.assert_not_called()
    reserve(run(kind="generate"), "dedup", "s", "u")
    assert APICall.objects.count() == 2
