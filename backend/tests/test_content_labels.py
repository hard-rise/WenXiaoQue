import json

import pytest
from core.models import Issue, Run
from core.services.content_labels import CATALOG, normalize_labels
from core.services.horizon import parse_analysis, prompts
from core.services.issues import generate_issue, publish_issue
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db


def test_catalog_is_public_and_prepares_future_fields():
    response = APIClient().get("/api/v1/content-labels/")
    assert response.status_code == 200
    assert response.data["max_labels"] == 3
    labels = response.data["labels"]
    assert len({label["id"] for label in labels}) == len(labels)
    assert {"math", "medicine", "education", "computing", "company"} <= {x["id"] for x in labels}
    assert all(row["group"] in {"field", "focus"} for row in CATALOG)


def test_unknown_duplicates_and_group_overflow_are_not_published():
    assert normalize_labels(["math", "math", "medicine", "education", "proof", "unknown", {}]) == [
        "math",
        "medicine",
        "proof",
    ]
    assert normalize_labels("math") == []


def test_analysis_uses_catalog_ids_and_prompt_explains_negative_mentions(article, topic):
    raw = json.dumps(
        {
            "score": 8,
            "summary": "实验只覆盖给定公理。",
            "quick_summary": "作者报告 AI 协助检查证明。",
            "reason": "验证方法",
            "tags": ["math", "proof", "不存在的领域"],
        }
    )
    assert parse_analysis(raw).tags == ["math", "proof"]
    system, _ = prompts(article, topic)
    assert "医学" in system and "教育" in system and "否定句" in system


def test_labels_are_copied_to_issue_and_editor_can_correct_or_clear(admin, analysis, user):
    analysis.tags = ["math", "proof"]
    analysis.save()
    draft = Issue.objects.get(
        pk=generate_issue(Run.objects.create(kind="generate", topic=analysis.topic))["issue_id"]
    )
    item = draft.items.get()
    assert item.snapshot["content_labels"] == ["math", "proof"]
    payload = {
        "item_id": item.pk,
        "title": "决策模型研究",
        "summary": "实验只覆盖给定环境。",
        "quick_summary": "作者提出新的决策方法。",
        "relevance": "关注适用范围",
        "content_labels": ["computing", "reasoning"],
    }
    url = f"/api/v1/admin/issues/{draft.pk}/edit-item/"
    client = APIClient()
    client.force_authenticate(user)
    assert client.post(url, payload, format="json").status_code == 403
    client.force_authenticate(admin)
    client.credentials(HTTP_IF_MATCH=client.get(url.split("edit-item")[0]).data["revision"])
    assert client.post(url, payload, format="json").status_code == 200
    item.refresh_from_db()
    assert item.snapshot["content_labels"] == ["computing", "reasoning"]
    client.credentials(HTTP_IF_MATCH=client.get(url.split("edit-item")[0]).data["revision"])
    assert client.post(url, {**payload, "content_labels": []}, format="json").status_code == 200
    item.refresh_from_db()
    assert item.snapshot["content_labels"] == []
    publish_issue(draft.pk)
    assert client.post(url, payload, format="json").status_code == 400


@pytest.mark.parametrize(
    "values",
    [
        ["invalid"],
        ["math", "math"],
        ["math", "medicine", "education"],
        ["math", "proof", "reasoning", "evaluation"],
    ],
)
def test_editor_rejects_invalid_label_sets(values):
    from core.serializers import EditItemInput

    data = EditItemInput(
        data={
            "item_id": 1,
            "title": "标题",
            "summary": "具体细节。",
            "relevance": "关联。",
            "content_labels": values,
        }
    )
    assert not data.is_valid()
    assert "content_labels" in data.errors


def test_older_editor_does_not_leave_stale_labels(admin, analysis):
    draft = Issue.objects.get(
        pk=generate_issue(Run.objects.create(kind="generate", topic=analysis.topic))["issue_id"]
    )
    item = draft.items.get()
    client = APIClient()
    client.force_authenticate(admin)
    client.credentials(HTTP_IF_MATCH=client.get(f"/api/v1/admin/issues/{draft.pk}/").data["revision"])
    response = client.post(
        f"/api/v1/admin/issues/{draft.pk}/edit-item/",
        {
            "item_id": item.pk,
            "title": "医学研究",
            "summary": "仅限已报告条件。",
            "relevance": "临床研究。",
        },
        format="json",
    )
    assert response.status_code == 200
    item.refresh_from_db()
    assert "content_labels" not in item.snapshot
