import pytest
from core.models import Issue, Run
from core.services.issues import generate_issue
from rest_framework.test import APIClient


@pytest.mark.django_db
def test_admin_can_remove_draft_item_and_empty_issue_cannot_publish(admin, analysis, user):
    run = Run.objects.create(kind="generate", topic=analysis.topic)
    issue = Issue.objects.get(pk=generate_issue(run)["issue_id"])
    item = issue.items.get()
    client = APIClient()
    client.force_authenticate(user)
    url = f"/api/v1/admin/issues/{issue.pk}/remove-item/"
    assert client.post(url, {"item_id": item.pk}).status_code == 403
    client.force_authenticate(admin)
    assert client.post(url, {"item_id": item.pk + 1}).status_code == 400
    result = client.post(url, {"item_id": item.pk}, HTTP_IF_MATCH=client.get(url.split("remove-item")[0]).data["revision"])
    assert result.status_code == 200
    assert result.data["body"] == "" and result.data["items"] == []
    assert client.post(f"/api/v1/admin/issues/{issue.pk}/publish/").status_code == 400


@pytest.mark.django_db
def test_published_item_remains_frozen(admin, issue):
    client = APIClient()
    client.force_authenticate(admin)
    response = client.post(
        f"/api/v1/admin/issues/{issue.pk}/remove-item/", {"item_id": issue.items.get().pk}
    )
    assert response.status_code == 400
    assert issue.items.count() == 1
