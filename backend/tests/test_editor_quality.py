import json
from datetime import datetime
from unittest.mock import patch

import pytest
from core.models import Analysis, Issue, Run
from core.services.ai import analyze
from core.services.evidence import analysis_evidence
from core.services.issues import generate_issue
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db


def draft(analysis):
    run = Run.objects.create(kind="generate", topic=analysis.topic)
    return Issue.objects.get(pk=generate_issue(run)["issue_id"])


def edit_payload(item):
    return {
        "item_id": item.pk,
        "title": "编辑后的标题",
        "summary": "据作者摘要报告，结果仍需核验。",
        "relevance": "关注验证过程。",
    }


def test_edit_item_syncs_issue_and_favorite_without_rewriting_evidence(admin, member, analysis):
    user = member
    issue = draft(analysis)
    item = issue.items.get()
    original = dict(item.snapshot)
    article_title, analysis_summary = analysis.article.title, analysis.summary
    client = APIClient()
    client.force_authenticate(admin)
    payload = {**edit_payload(item), "url": "https://untrusted.example/spoof"}
    client.credentials(HTTP_IF_MATCH=client.get(f"/api/v1/admin/issues/{issue.pk}/").data["revision"] or "")
    response = client.post(f"/api/v1/admin/issues/{issue.pk}/edit-item/", payload)
    assert response.status_code == 200
    snapshot = response.data["items"][0]["snapshot"]
    assert snapshot["summary"] == payload["summary"]
    assert payload["summary"] in response.data["body"]
    assert snapshot["url"] == original["url"]
    assert snapshot["publication_status"] == original["publication_status"]
    assert snapshot["edited_at"]
    analysis.refresh_from_db()
    analysis.article.refresh_from_db()
    assert analysis.summary == analysis_summary
    assert analysis.article.title == article_title
    token = client.post("/api/v1/admin/issues/batch-publish/", {"ids": [issue.pk]}, format="json").data["revision"]
    assert client.post(f"/api/v1/admin/issues/{issue.pk}/publish/", {"revision": token}).status_code == 200
    client.force_authenticate(user)
    result = client.post("/api/v1/me/favorites/", {"item": item.pk})
    assert result.status_code == 201
    assert result.data["snapshot"]["summary"] == payload["summary"]
    assert "evidence" not in result.data["snapshot"]


def test_edit_item_denies_guest_reader_wrong_issue_and_invalid_text(admin, user, analysis):
    issue = draft(analysis)
    item = issue.items.get()
    other = Issue.objects.create(
        topic=issue.topic,
        title="另一刊物",
        period_start=issue.period_end,
        period_end=issue.period_end,
    )
    url = f"/api/v1/admin/issues/{issue.pk}/edit-item/"
    payload = edit_payload(item)
    client = APIClient()
    assert client.post(url, payload).status_code == 403
    client.force_authenticate(user)
    assert client.post(url, payload).status_code == 403
    client.force_authenticate(admin)
    assert client.post(f"/api/v1/admin/issues/{other.pk}/edit-item/", payload).status_code == 400
    assert client.post(url, {**payload, "summary": "   "}).status_code == 400
    assert client.post(url, {**payload, "title": "长" * 1001}).status_code == 400
    assert client.post(url, {"item_id": item.pk}).status_code == 400
    item.refresh_from_db()
    assert item.snapshot["summary"] == analysis.summary


def test_edit_item_cannot_change_published_issue(admin, issue):
    item = issue.items.get()
    before = dict(item.snapshot)
    client = APIClient()
    client.force_authenticate(admin)
    client.credentials(HTTP_IF_MATCH=client.get(f"/api/v1/admin/issues/{issue.pk}/").data["revision"] or "")
    response = client.post(f"/api/v1/admin/issues/{issue.pk}/edit-item/", edit_payload(item))
    assert response.status_code == 400
    item.refresh_from_db()
    assert item.snapshot == before


def test_evidence_is_saved_input_and_admin_only(admin, user, analysis):
    analysis.input_snapshot = {
        "title": "当时的标题",
        "content": "当时交给模型的摘要。",
        "state": "summary",
        "publication_status": "preprint",
        "truncated": False,
    }
    analysis.save()
    analysis.article.content = "后来重新采集的新正文。"
    analysis.article.save()
    client = APIClient()
    url = "/api/v1/admin/analyses/"
    assert client.get(url).status_code == 403
    client.force_authenticate(user)
    assert client.get(url).status_code == 403
    client.force_authenticate(admin)
    evidence = client.get(url).data["results"][0]["evidence"]
    assert evidence["content"] == "当时交给模型的摘要。"
    assert evidence["title"] == "当时的标题"
    assert any("同行评审" in message for message in evidence["warnings"])
    assert any("材料有限" in message for message in evidence["warnings"])


def test_legacy_input_does_not_infer_missing_metadata_from_current_article(analysis):
    analysis.input_snapshot = {"content": "历史摘要", "state": "summary"}
    analysis.article.publication_status = "preprint"
    analysis.reason = "证明商业可行性"
    evidence = analysis_evidence(analysis)
    assert evidence["publication_status"] == "unknown"
    assert evidence["truncated"] is None
    assert any("历史记录" in message for message in evidence["warnings"])
    assert any("评价性表述" in message for message in evidence["warnings"])
    analysis.input_snapshot = {}
    assert any("未保存" in message for message in analysis_evidence(analysis)["warnings"])


@pytest.mark.parametrize("source_limit", [6000, 16000])
def test_analysis_records_exact_excerpt_and_limits(article, topic, settings, source_limit):
    settings.AI_SOURCE_MAX_CHARS = source_limit
    article.content = "LLM proof " + "已有材料 " * 4000 + "不应进入输入的尾部"
    article.publication_status = "preprint"
    article.save()
    run = Run.objects.create(kind="analyze", topic=topic)
    result = json.dumps(
        {
            "score": 8,
            "summary": "作者报告的结果。",
            "quick_summary": "AI 协助检查数学证明。",
            "reason": "涉及数学验证。",
            "tags": ["数学"],
        }
    )
    with patch("core.services.ai.complete", return_value=result) as model:
        report = analyze(run)
    assert report["analyzed"] == 1
    row = Analysis.objects.get(run=run)
    assert row.input_snapshot["content"] == article.content[:source_limit]
    assert row.input_snapshot["truncated"] is True
    assert row.input_snapshot["publication_status"] == "preprint"
    assert row.input_snapshot["url"] == article.url
    assert datetime.fromisoformat(row.input_snapshot["published_at"]) == article.published_at
    sent_user_prompt = model.call_args.args[3]
    assert "不应进入输入的尾部" not in sent_user_prompt
    assert "材料是否截断：是" in sent_user_prompt


def test_rebuild_body_keeps_research_status_when_item_is_edited(admin, analysis):
    issue = draft(analysis)
    item = issue.items.get()
    item.snapshot["publication_status"] = "preprint"
    item.save()
    client = APIClient()
    client.force_authenticate(admin)
    client.credentials(HTTP_IF_MATCH=client.get(f"/api/v1/admin/issues/{issue.pk}/").data["revision"] or "")
    response = client.post(f"/api/v1/admin/issues/{issue.pk}/edit-item/", edit_payload(item))
    assert response.status_code == 200
    assert "不代表已通过同行评审" in response.data["body"]


def test_queued_rebuild_preserves_edits_even_when_timestamp_does_not_change(analysis):
    from core.services.jobs import enqueue

    issue = draft(analysis)
    run = enqueue("generate", topic=analysis.topic, params={"replace_draft": True})
    # Emulate two saves at the same clock resolution.
    Issue.objects.filter(pk=issue.pk).update(body="同一时间刻度内的新编辑")
    result = generate_issue(run)
    assert result["unchanged"] is True
    issue.refresh_from_db()
    assert issue.body == "同一时间刻度内的新编辑"
