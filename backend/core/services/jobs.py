import hashlib
import json

from django.conf import settings
from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from core.models import Delivery, Issue, Run, Topic

from .ai import BudgetStopped
from .periods import issue_period, previous_week

KINDS = {"collect", "analyze", "generate", "deliver"}


def enqueue(kind, topic=None, params=None, schedule_key=None):
    if kind not in KINDS:
        raise ValueError("unknown_job_kind")
    params = dict(params or {})
    if params.get("allow_current_week") and (kind not in {"analyze", "generate"} or not params.get("week_start")):
        raise ValueError("本周截稿仅适用于指定周期的分析与生成任务。")
    if kind == "analyze" and params.get("week_start"):
        start, _ = issue_period(params["week_start"], allow_current=params.get("allow_current_week", False))
        params["week_start"] = start.date().isoformat()
    if kind == "generate":
        if topic is None:
            raise ValueError("生成周刊需要主题。")
        start, _ = issue_period(params.get("week_start"), allow_current=params.get("allow_current_week", False))
        params["week_start"] = start.date().isoformat()
        if params.get("replace_draft"):
            from .issues import issue_revision

            issue = Issue.objects.filter(topic=topic, period_start=start).first()
            params["expected_issue_updated_at"] = issue.updated_at.isoformat() if issue else None
            params["expected_issue_revision"] = issue_revision(issue) if issue else None
    active = hashlib.sha256(
        json.dumps([kind, topic.pk if topic else None, params], sort_keys=True).encode()
    ).hexdigest()
    try:
        with transaction.atomic():
            return Run.objects.create(
                kind=kind, topic=topic, params=params, active_key=active, schedule_key=schedule_key
            )
    except IntegrityError:
        row = Run.objects.filter(schedule_key=schedule_key).first() if schedule_key else None
        return row or Run.objects.get(active_key=active)


def process_one():
    # Advisory lock spans the process; no transaction is held across external requests.
    lock = (
        "wqx-worker-" + hashlib.sha256(connection.settings_dict["NAME"].encode()).hexdigest()[:20]
    )
    with connection.cursor() as cursor:
        cursor.execute("SELECT GET_LOCK(%s,0)", [lock])
        if cursor.fetchone()[0] != 1:
            return False
    try:
        Run.objects.filter(status="running").update(
            status="interrupted",
            active_key=None,
            finished_at=timezone.now(),
            error="worker_interrupted",
        )
        Delivery.objects.filter(status="sending").update(
            status="unknown", error="worker_interrupted"
        )
        with transaction.atomic():
            run = Run.objects.select_for_update().filter(status="queued").order_by("id").first()
            if not run:
                return False
            run.status = "running"
            run.started_at = timezone.now()
            run.heartbeat_at = timezone.now()
            run.save()
        try:
            if run.kind == "collect":
                from .collection import collect_all

                result = collect_all(run)
            elif run.kind == "analyze":
                from .ai import analyze

                result = analyze(run)
            elif run.kind == "generate":
                from .issues import generate_issue

                result = generate_issue(run)
            else:
                from .mail import deliver_issue

                result = deliver_issue(run.params["issue_id"])
            run.report = result
            run.status = (
                "partial" if result.get("partial") or result.get("unknown") else "succeeded"
            )
        except BudgetStopped as exc:
            run.status = "budget_stopped"
            run.error = str(exc)
        except Exception as exc:
            run.status = "failed"
            run.error = type(exc).__name__
        run.finished_at = timezone.now()
        run.heartbeat_at = timezone.now()
        run.active_key = None
        run.save()
        return True
    finally:
        with connection.cursor() as cursor:
            cursor.execute("SELECT RELEASE_LOCK(%s)", [lock])


def schedule_tick(now=None):
    if not settings.SCHEDULER_ENABLED:
        return []
    local = timezone.localtime(now or timezone.now())
    queued = []
    for hour in settings.COLLECT_HOURS:
        if local.hour == hour:
            key = f"collect:{local:%Y-%m-%d}:{hour}"
            queued.append(enqueue("collect", schedule_key=key).pk)
    if local.hour == settings.ANALYZE_HOUR:
        queued.append(enqueue("analyze", schedule_key=f"analyze:{local:%Y-%m-%d}").pk)
    if local.weekday() == 0 and local.hour == settings.WEEKLY_HOUR:
        for topic in Topic.objects.filter(enabled=True):
            queued.append(
                enqueue(
                    "generate",
                    topic=topic,
                    params={"week_start": previous_week(local)[0].date().isoformat()},
                    schedule_key=f"generate:{topic.pk}:{local:%Y-%m-%d}",
                ).pk
            )
    return queued
