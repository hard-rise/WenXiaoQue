"""Atomic budget reservations shared by every topic in an editorial week."""

from datetime import date, timedelta
from decimal import ROUND_UP, Decimal

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from core.models import APICall, BudgetMonth, BudgetWeek

from .periods import BEIJING, previous_week


class BudgetStopped(Exception):
    pass


def edition_week(run, analysis=None):
    if run.params.get("week_start"):
        start = date.fromisoformat(str(run.params["week_start"]))
        if start.weekday() != 0:
            raise ValueError("Budget period must start on Monday")
        return start
    if analysis is not None:
        day = timezone.localtime(analysis.article.effective_at, BEIJING).date()
    elif run.kind == "generate":
        return previous_week(run.created_at)[0].date()
    else:
        day = timezone.localtime(run.created_at, BEIJING).date()
    return day - timedelta(days=day.weekday())


def reserve(run, stage, system, user, analysis=None):
    if not settings.AI_ENABLED:
        raise BudgetStopped("AI_DISABLED")
    if not settings.AI_API_KEY or settings.AI_INPUT_PRICE <= 0 or settings.AI_OUTPUT_PRICE <= 0:
        raise BudgetStopped("AI_KEY_OR_PRICE_MISSING")
    now = timezone.localtime(timezone.now(), BEIJING)
    month = now.strftime("%Y-%m")
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    week = edition_week(run, analysis)
    # UTF-8 bytes plus protocol overhead conservatively bound text input tokens.
    upper_in = len((system + user).encode("utf-8")) + 1024
    if upper_in > 128000:
        raise BudgetStopped("INPUT_TOO_LARGE")
    cost = (
        (
            Decimal(upper_in) * settings.AI_INPUT_PRICE
            + Decimal(settings.AI_MAX_OUTPUT_TOKENS) * settings.AI_OUTPUT_PRICE
        )
        / Decimal(1_000_000)
    ).quantize(Decimal(".000001"), rounding=ROUND_UP)
    BudgetMonth.objects.get_or_create(month=month, defaults={"limit": settings.AI_MONTH_BUDGET})
    BudgetWeek.objects.get_or_create(week_start=week, defaults={"limit": settings.AI_WEEK_BUDGET})
    with transaction.atomic():
        # Always lock month -> week -> request in both reservation and settlement.
        monthly = BudgetMonth.objects.select_for_update().get(month=month)
        weekly = BudgetWeek.objects.select_for_update().get(week_start=week)
        monthly.limit = settings.AI_MONTH_BUDGET
        weekly.limit = settings.AI_WEEK_BUDGET
        if (
            settings.AI_DAILY_REQUESTS
            and APICall.objects.filter(created_at__gte=day).exclude(status="denied").count()
            >= settings.AI_DAILY_REQUESTS
        ):
            raise BudgetStopped("DAILY_REQUEST_LIMIT")
        if monthly.limit is not None and monthly.spent + cost > monthly.limit:
            raise BudgetStopped("MONTH_BUDGET_LIMIT")
        # Keep 5% for final event deduplication across the five issues.
        available = weekly.limit if stage == "dedup" else weekly.limit * Decimal(".95")
        if weekly.spent + cost > available:
            raise BudgetStopped("WEEK_BUDGET_LIMIT")
        monthly.spent += cost
        weekly.spent += cost
        monthly.save()
        weekly.save()
        return APICall.objects.create(
            run=run,
            analysis=analysis,
            budget_week=weekly,
            stage=stage,
            model=settings.AI_MODEL,
            reserved_cost=cost,
            accounted_cost=cost,
            price_snapshot={
                "input": str(settings.AI_INPUT_PRICE),
                "output": str(settings.AI_OUTPUT_PRICE),
                "unit": "CNY/million tokens",
                "month": month,
                "week_start": week.isoformat(),
                "provider": settings.AI_PROVIDER,
                "basis": "peak_uncached_upper_bound"
                if settings.AI_PROVIDER == "deepseek"
                else "configured_rates",
            },
        )


def settle(call, incoming, outgoing):
    cost = (
        (
            Decimal(incoming) * Decimal(call.price_snapshot["input"])
            + Decimal(outgoing) * Decimal(call.price_snapshot["output"])
        )
        / Decimal(1_000_000)
    ).quantize(Decimal(".000001"), rounding=ROUND_UP)
    with transaction.atomic():
        monthly = BudgetMonth.objects.select_for_update().get(month=call.price_snapshot["month"])
        weekly = (
            BudgetWeek.objects.select_for_update().get(pk=call.budget_week_id)
            if call.budget_week_id
            else None
        )
        current = APICall.objects.select_for_update().get(pk=call.pk)
        delta = cost - current.accounted_cost
        monthly.spent += delta
        monthly.save(update_fields=["spent"])
        if weekly:
            weekly.spent += delta
            weekly.save(update_fields=["spent"])
        current.input_tokens = incoming
        current.output_tokens = outgoing
        current.accounted_cost = cost
        current.status = "succeeded"
        current.save()
    call.refresh_from_db()
