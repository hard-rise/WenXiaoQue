from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from core.models import Issue, Run
from core.services.issues import generate_issue
from core.services.jobs import enqueue, process_one, schedule_tick
from core.services.periods import issue_period, previous_week
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db


def test_historical_period_boundary_and_reject_unfinished_week():
    now = datetime(2026, 10, 11, 16, tzinfo=timezone.utc)
    start, end = issue_period("2026-10-05", now)
    assert start.isoformat() == "2026-10-05T00:00:00+08:00"
    assert end.isoformat() == "2026-10-12T00:00:00+08:00"
    assert issue_period(None, now) == (start, end)
    for invalid in ("2026-10-06", "2026-10-12", "2026-10-19", "bad-date", ""):
        with pytest.raises(ValueError):
            issue_period(invalid, now)


def test_admin_selects_period_and_readers_cannot_enqueue(admin, user, topic):
    client = APIClient()
    start = previous_week()[0].date().isoformat()
    payload = {"kind": "generate", "topic": topic.pk, "week_start": start}
    client.force_authenticate(user)
    assert client.post("/api/v1/admin/runs/", payload).status_code == 403
    client.force_authenticate(admin)
    response = client.post("/api/v1/admin/runs/", payload)
    assert response.status_code == 202
    assert response.data["params"]["week_start"] == start
    repeated = client.post("/api/v1/admin/runs/", {"kind": "generate", "topic": topic.pk})
    assert repeated.data["id"] == response.data["id"]
    payload["week_start"] = previous_week()[1].date().isoformat()
    assert client.post("/api/v1/admin/runs/", payload).status_code == 400
    payload["week_start"] = "invalid"
    assert client.post("/api/v1/admin/runs/", payload).status_code == 400
    assert (
        client.post("/api/v1/admin/runs/", {"kind": "collect", "week_start": start}).status_code
        == 400
    )


def test_queue_freezes_period_even_if_worker_runs_next_week(topic):
    queued_at = datetime(2026, 10, 11, 15, 59, tzinfo=timezone.utc)
    with patch("django.utils.timezone.now", return_value=queued_at):
        run = enqueue("generate", topic=topic)
    assert run.params["week_start"] == "2026-09-28"
    with patch("django.utils.timezone.now", return_value=queued_at + timedelta(minutes=2)):
        assert process_one()
    run.refresh_from_db()
    assert run.status == "succeeded"
    issue = Issue.objects.get(pk=run.report["issue_id"])
    assert issue.period_start.date().isoformat() == "2026-09-27"  # UTC storage
    assert (
        issue.period_start.astimezone(previous_week()[0].tzinfo).date().isoformat() == "2026-09-28"
    )


def test_scheduler_persists_beijing_week(topic, settings):
    settings.SCHEDULER_ENABLED = True
    when = datetime(2026, 10, 12, 1, tzinfo=timezone.utc)
    with patch("django.utils.timezone.now", return_value=when):
        schedule_tick(when)
    assert Run.objects.get(kind="generate").params["week_start"] == "2026-10-05"


def test_historical_generation_uses_only_selected_week(analysis):
    start, _ = previous_week()
    empty_run = enqueue(
        "generate",
        topic=analysis.topic,
        params={"week_start": (start - timedelta(days=7)).date().isoformat()},
    )
    assert generate_issue(empty_run)["items"] == 0
    run = enqueue("generate", topic=analysis.topic, params={"week_start": start.date().isoformat()})
    result = generate_issue(run)
    assert result["items"] == 1
    issue = Issue.objects.get(pk=result["issue_id"])
    assert issue.items.get().article_id == analysis.article_id


def test_existing_draft_preserved_without_ai_call(analysis):
    run = enqueue("generate", topic=analysis.topic)
    issue = Issue.objects.get(pk=generate_issue(run)["issue_id"])
    issue.body = "人工编辑后保留的正文"
    issue.save()
    item_id = issue.items.get().pk
    with patch("core.services.issues.complete") as model:
        assert generate_issue(run)["unchanged"]
    model.assert_not_called()
    issue.refresh_from_db()
    assert issue.body == "人工编辑后保留的正文" and issue.items.get().pk == item_id


def test_explicit_rebuild_and_edits_after_queue_are_protected(analysis):
    first = enqueue("generate", topic=analysis.topic)
    issue = Issue.objects.get(pk=generate_issue(first)["issue_id"])
    issue.body = "编辑稿"
    issue.save()
    rebuild = enqueue("generate", topic=analysis.topic, params={"replace_draft": True})
    assert generate_issue(rebuild)["items"] == 1
    issue.refresh_from_db()
    assert analysis.summary in issue.body
    later = enqueue("generate", topic=analysis.topic, params={"replace_draft": True})
    issue.body = "排队后又修改了正文"
    issue.save()
    with patch("core.services.issues.complete") as model:
        assert generate_issue(later)["unchanged"]
    model.assert_not_called()
    issue.refresh_from_db()
    assert issue.body == "排队后又修改了正文"


def test_rebuild_never_changes_published_issue(issue):
    old_body = issue.body
    item_id = issue.items.get().pk
    run = enqueue("generate", topic=issue.topic, params={"replace_draft": True})
    with patch("core.services.issues.complete") as model:
        assert generate_issue(run)["unchanged"]
    model.assert_not_called()
    issue.refresh_from_db()
    assert issue.body == old_body and issue.items.get().pk == item_id


def test_rebuild_queued_before_another_draft_is_created_preserves_new_draft(analysis):
    rebuild = enqueue("generate", topic=analysis.topic, params={"replace_draft": True})
    initial = Run.objects.create(kind="generate", topic=analysis.topic)
    issue = Issue.objects.get(pk=generate_issue(initial)["issue_id"])
    issue.body = "排队后才创建并编辑的草稿"
    issue.save()
    assert generate_issue(rebuild)["unchanged"]
    issue.refresh_from_db()
    assert issue.body == "排队后才创建并编辑的草稿"


def test_edit_during_model_dedup_is_not_overwritten(analysis, source):
    from core.models import Analysis
    from core.services.ai import fingerprint
    from core.services.collection import upsert_article

    first = enqueue("generate", topic=analysis.topic)
    issue = Issue.objects.get(pk=generate_issue(first)["issue_id"])
    other, _ = upsert_article(
        source,
        {
            "url": "https://example.org/another-proof",
            "title": "Another LLM proof",
            "content": "Another LLM mathematical proof. " * 25,
            "content_state": "summary",
            "published_at": analysis.article.published_at,
        },
    )
    key = fingerprint(other, analysis.topic)
    Analysis.objects.create(
        article=other,
        topic=analysis.topic,
        run=analysis.run,
        status="succeeded",
        fingerprint=key,
        cache_key=key,
        model=analysis.model,
        prompt_version=analysis.prompt_version,
        topic_version=analysis.topic_version,
        score=8,
        summary="第二个测试摘要",
        reason="测试主题关联",
    )
    rebuild = enqueue("generate", topic=analysis.topic, params={"replace_draft": True})

    def edit_while_waiting(*args):
        issue.body = "模型去重期间保存的编辑内容"
        issue.save()
        return '{"duplicates": []}'

    with patch("core.services.issues.complete", side_effect=edit_while_waiting):
        assert generate_issue(rebuild)["unchanged"]
    issue.refresh_from_db()
    assert issue.body == "模型去重期间保存的编辑内容"
    assert issue.items.count() == 1
