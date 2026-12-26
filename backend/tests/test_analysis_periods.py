import json
from datetime import timedelta
from unittest.mock import patch

import pytest
from core.models import Analysis
from core.services.ai import analyze
from core.services.collection import upsert_article
from core.services.jobs import enqueue
from core.services.periods import previous_week
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db
MODEL_RESULT = json.dumps(
    {"score": 8, "summary": "作者报告的结果。", "quick_summary": "AI 协助检查数学证明。", "reason": "数学验证", "tags": []}
)


def add_article(source, name, published_at):
    return upsert_article(
        source,
        {
            "url": "https://example.org/" + name,
            "title": "LLM proof " + name,
            "content": "LLM mathematical proof " * 20,
            "content_state": "summary",
            "published_at": published_at,
        },
    )[0]


def test_analysis_uses_beijing_period_and_reuses_successful_results(source, topic):
    start, end = previous_week()
    add_article(source, "before", start - timedelta(seconds=1))
    first = add_article(source, "first", start)
    last = add_article(source, "last", end - timedelta(seconds=1))
    add_article(source, "next", end)
    run = enqueue("analyze", topic=topic, params={"week_start": start.date().isoformat()})
    with patch("core.services.ai.complete", return_value=MODEL_RESULT) as model:
        report = analyze(run)
    assert report["analyzed"] == 2 and model.call_count == 2
    assert set(Analysis.objects.filter(run=run).values_list("article_id", flat=True)) == {
        first.pk,
        last.pk,
    }
    with patch("core.services.ai.complete") as model:
        assert analyze(run)["cache_hits"] == 2
        model.assert_not_called()


def test_selected_week_still_respects_global_daily_article_limit(source, topic, settings):
    settings.AI_DAILY_ARTICLES = 1
    start, _ = previous_week()
    add_article(source, "one", start + timedelta(days=1))
    add_article(source, "two", start + timedelta(days=2))
    run = enqueue("analyze", topic=topic, params={"week_start": start.date().isoformat()})
    with patch("core.services.ai.complete", return_value=MODEL_RESULT) as model:
        assert analyze(run)["analyzed"] == 1
        assert model.call_count == 1


def test_admin_can_select_analysis_week_but_reader_and_invalid_periods_are_denied(admin, user):
    client = APIClient()
    start, end = previous_week()
    payload = {"kind": "analyze", "week_start": start.date().isoformat()}
    client.force_authenticate(user)
    assert client.post("/api/v1/admin/runs/", payload).status_code == 403
    client.force_authenticate(admin)
    response = client.post("/api/v1/admin/runs/", payload)
    assert response.status_code == 202
    assert response.data["params"]["week_start"] == payload["week_start"]
    assert (
        client.post(
            "/api/v1/admin/runs/", {**payload, "week_start": end.date().isoformat()}
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/v1/admin/runs/",
            {**payload, "week_start": (start.date() + timedelta(days=1)).isoformat()},
        ).status_code
        == 400
    )
    assert client.post("/api/v1/admin/runs/", {**payload, "replace_draft": True}).status_code == 400


def test_selected_analysis_period_survives_delayed_execution(source, topic):
    start, end = previous_week()
    article = add_article(source, "historical", start + timedelta(days=1))
    run = enqueue("analyze", topic=topic, params={"week_start": start.date().isoformat()})
    with (
        patch("django.utils.timezone.now", return_value=end + timedelta(days=21)),
        patch("core.services.ai.complete", return_value=MODEL_RESULT),
    ):
        assert analyze(run)["analyzed"] == 1
    assert Analysis.objects.get(run=run).article_id == article.pk
