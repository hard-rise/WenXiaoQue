import json
from unittest.mock import patch

import pytest
from core.models import Analysis, Issue, Run
from core.services.ai import analyze
from core.services.horizon import parse_analysis, prompts
from core.services.issues import generate_issue, render_issue_body
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db


def model_result(**overrides):
    return json.dumps(
        {
            "score": 8,
            "summary": "作者报告了验证结果，实验限于给定条件，尚不能推广至所有任务。",
            "reason": "关注验证适用范围。",
            "tags": ["AI"],
            "quick_summary": "作者报告用 AI 协助验证，结论限于给定条件。",
            **overrides,
        }
    )


@pytest.mark.parametrize("brief", ["长" * 51, "", None, 123])
def test_invalid_brief_is_rejected(brief):
    with pytest.raises(ValueError):
        parse_analysis(model_result(quick_summary=brief, summary="详细解读。" * 30))


def test_brief_is_saved_and_frozen_in_generated_issue(article, topic):
    run = Run.objects.create(kind="analyze", topic=topic)
    with patch("core.services.ai.complete", return_value=model_result()):
        assert analyze(run)["analyzed"] == 1
    row = Analysis.objects.get(run=run)
    assert len(row.quick_summary) <= 50
    draft = Issue.objects.get(
        pk=generate_issue(Run.objects.create(kind="generate", topic=topic))["issue_id"]
    )
    assert draft.items.get().snapshot["quick_summary"] == row.quick_summary
    assert f"速读：{row.quick_summary}" in draft.body
    assert row.summary in draft.body


def test_editor_can_review_brief_but_cannot_exceed_limit(admin, analysis):
    issue = Issue.objects.get(
        pk=generate_issue(Run.objects.create(kind="generate", topic=analysis.topic))["issue_id"]
    )
    item = issue.items.get()
    client = APIClient()
    client.force_authenticate(admin)
    data = {
        "item_id": item.pk,
        "title": "编辑标题",
        "summary": "详细解读。",
        "relevance": "适用条件。",
        "quick_summary": "短摘要保留必要限定。",
    }
    url = f"/api/v1/admin/issues/{issue.pk}/edit-item/"
    client.credentials(HTTP_IF_MATCH=client.get(url.split("edit-item")[0]).data["revision"])
    response = client.post(url, data)
    assert response.status_code == 200
    assert "速读：短摘要保留必要限定。" in response.data["body"]
    client.credentials(HTTP_IF_MATCH=response.data["revision"])
    for key, text in [
        ("quick_summary", "长" * 51),
        ("summary", "长" * 151),
        ("summary", data["quick_summary"] + "更多细节。"),
        ("summary", "研究将PPG与ICD诊断配对。"),
    ]:
        invalid = client.post(url, {**data, key: text})
        assert invalid.status_code == 400 and key in invalid.data["error"]["details"]
        item.refresh_from_db()
        assert item.snapshot["summary"] == data["summary"]
    data.pop("quick_summary")
    assert client.post(url, data).status_code == 200
    item.refresh_from_db()
    assert item.snapshot["quick_summary"] == ""


def test_prompt_and_body_keep_provenance(article, topic):
    system, _ = prompts(article, topic)
    assert "quick_summary" in system and "50个字符" in system
    body = render_issue_body(
        [
            {
                "title": "研究",
                "quick_summary": "作者报告，尚需核验。",
                "summary": "详细结果。",
                "relevance": "关注前提。",
                "url": "https://example.org",
                "publication_status": "preprint",
            }
        ]
    )
    assert "同行评审" in body and "作者报告" in body
    assert "关注点：" not in body
    assert "150个字符" in system and "不得重复" in system


@pytest.mark.parametrize("report", ["长" * 151, "", "作者报告用AI协助验证，结论限于给定条件！补充细节。"])
def test_long_empty_or_repeated_report_is_rejected(report):
    with pytest.raises(ValueError):
        parse_analysis(model_result(summary=report))


def test_detail_limit_is_inclusive_and_subject_names_can_recur():
    result = parse_analysis(model_result(summary="细" * 150))
    assert len(result.summary) == 150
    result = parse_analysis(model_result(
        quick_summary="作者报告 AI 能辅助检查证明。",
        summary="AI 只处理给定公理中的候选，尚不支持其他条件。",
    ))
    assert "尚不支持" in result.summary


def test_missing_brief_is_not_filled_with_the_same_report():
    value = json.loads(model_result())
    value.pop("quick_summary")
    with pytest.raises(ValueError):
        parse_analysis(json.dumps(value))



def test_edit_rejects_duplicate_note_without_losing_original(analysis,admin):
    analysis.article.publication_status = "preprint"
    analysis.article.save()
    from core.services.ai import fingerprint
    analysis.fingerprint = fingerprint(analysis.article, analysis.topic)
    analysis.save()
    issue = Issue.objects.get(pk=generate_issue(Run.objects.create(kind="generate",topic=analysis.topic))["issue_id"])
    item = issue.items.get()
    client = APIClient()
    client.force_authenticate(admin)
    url = f"/api/v1/admin/issues/{issue.pk}/"
    before = client.get(url).data
    form = dict(item_id=item.pk, title="研究",summary="仅见预印本摘要，缺少样本量。",relevance="验证")
    res = client.post(url+"edit-item/",form,HTTP_IF_MATCH=before["revision"])
    assert res.status_code == 400 and "summary" in res.data["error"]["details"]
    assert client.get(url).data["body"] == before["body"]
    form["summary"]="摘要没有列出参与研究的人数。"
    res = client.post(url+"edit-item/",form,HTTP_IF_MATCH=before["revision"])
    assert res.status_code == 200 and res.data["body"].count("同行评审") == 1
