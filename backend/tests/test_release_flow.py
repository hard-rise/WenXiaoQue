from unittest.mock import patch

import pytest
from core.models import Delivery, Issue, IssueItem, ItemReading, Run, Subscription
from core.services.issues import generate_issue
from core.services.presentation import reading_cards
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db


@pytest.fixture
def manuscript(admin, analysis):
    issue = Issue.objects.get(pk=generate_issue(Run.objects.create(kind="generate", topic=analysis.topic))["issue_id"])
    client = APIClient()
    client.force_authenticate(admin)
    return client, issue, f"/api/v1/admin/issues/{issue.pk}/"


def test_two_editors_cannot_overwrite_or_release_stale_copy(manuscript, user):
    client, issue, url = manuscript
    Subscription.objects.create(user=user, topic=issue.topic)
    preview = client.post("/api/v1/admin/issues/batch-publish/", {"ids": [issue.pk]}, format="json").data
    old = client.get(url).data["revision"]
    assert old == preview["rows"][0]["draft_revision"]
    assert client.patch(url, {"title": "stale"}).status_code == 400
    assert client.patch(url, {"title": "最新稿"}, HTTP_IF_MATCH=old).status_code == 200
    assert client.patch(url, {"title": "覆盖"}, HTTP_IF_MATCH=old).status_code == 400
    assert client.post(url+"remove-item/", {"item_id": issue.items.get().pk}, HTTP_IF_MATCH=old).status_code == 400
    assert client.post(url+"publish/").status_code == 400
    assert client.post(url+"publish/", {"revision": preview["revision"]}).status_code == 400
    issue.refresh_from_db()
    assert (issue.title, issue.status) == ("最新稿", "draft")
    assert not Delivery.objects.exists()
    assert not Run.objects.filter(schedule_key=f"issue:{issue.pk}:publish-mail").exists()


def test_previews_recheck_subscriptions(manuscript, user):
    client, issue, url = manuscript
    sub = Subscription.objects.create(user=user, topic=issue.topic)
    preview = client.post("/api/v1/admin/issues/batch-publish/", {"ids": [issue.pk]}, format="json").data
    sub.delete()
    assert client.post(url+"publish/", {"revision": preview["revision"]}).status_code == 400
    assert not Delivery.objects.exists()


def test_intro_cutoff_index_and_fallback(manuscript):
    client, issue, url = manuscript
    item = issue.items.get()
    other = item.article
    other.pk = None
    other.url_hash = "a5"*32
    other.save()
    second = IssueItem.objects.create(issue=issue, article=other, analysis=item.analysis, snapshot=item.snapshot, position=2)
    issue.coverage = {"note": "本期截稿：周日。"}
    issue.body = "本期截稿：周日。\n\n编辑手记\n\n"+issue.body+"\n\n2. 次条\n补充细节"
    issue.save()
    ItemReading.objects.filter(item__issue=issue).delete()
    with patch("core.services.presentation.reading_cards", wraps=reading_cards) as parse:
        rev = client.get(url).data["revision"]
        assert parse.call_count == 1
    response = client.post(url+"edit-item/", dict(item_id=item.pk, title="更新", summary="正文", relevance="影响"), HTTP_IF_MATCH=rev)
    assert response.status_code == 200
    assert response.data["body"].startswith("本期截稿：周日。\n\n编辑手记")
    assert "次条\n补充细节" in response.data["body"]
    assert response.data["items"][0]["reading"]["title"] == "更新"
    result = client.post(url+"remove-item/", {"item_id": second.pk}, HTTP_IF_MATCH=response.data["revision"])
    assert result.status_code == 200
    assert result.data["body"].count("本期截稿") == 1 and "编辑手记" in result.data["body"]
    assert result.data["coverage"]["selected_count"] == 1
    assert ItemReading.objects.filter(item__issue=issue).count() == 1


@pytest.mark.parametrize("operation", ["remove-item", "edit-item"])
def test_broken_numbering_preserves_original(manuscript, operation):
    client, issue, url = manuscript
    item = issue.items.get()
    issue.body = "导语与手写说明\n\n3. 待核对条目"
    issue.save()
    before = issue.body
    original = item.snapshot
    revision = client.get(url).data["revision"]
    payload = {"item_id": item.pk}
    if operation == "edit-item":
        payload.update(title="新标题", summary="修改稿", relevance="说明")
    response = client.post(f"{url}{operation}/", payload, HTTP_IF_MATCH=revision)
    assert response.status_code == 400 and "编号" in str(response.data)
    issue.refresh_from_db()
    assert issue.body == before and issue.items.get().snapshot == original
    assert client.get(url).data["revision"] == revision
