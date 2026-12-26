from datetime import timedelta

import pytest
from core.models import Issue, Topic
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db


def test_public_index_excludes_drafts_empty_and_private_content(issue):
    Issue.objects.create(
        topic=issue.topic,
        period_start=issue.period_start - timedelta(days=7),
        period_end=issue.period_end - timedelta(days=7),
        status="draft",
        title="private draft",
    )
    Issue.objects.create(
        topic=issue.topic,
        period_start=issue.period_start - timedelta(days=14),
        period_end=issue.period_end - timedelta(days=14),
        status="empty",
        title="empty",
    )
    result = APIClient().get("/api/v1/issues/editions/")
    assert result.status_code == 200
    assert [r["id"] for r in result.data] == [issue.pk]
    assert result.data[0]["item_count"] == 1
    assert result.data[0]["topic"]["has_published_issue"] is True
    assert set(result.data[0]) == {
        "id",
        "title",
        "topic",
        "period_start",
        "period_end",
        "item_count",
    }
    assert "body" not in result.data[0] and "delivery_run" not in result.data[0]


def test_admin_index_also_shows_only_published_and_ordered(issue, admin):
    other = Topic.objects.create(slug="ai-medicine", name="AI 与医疗")
    newer = Issue.objects.create(
        topic=other,
        period_start=issue.period_start + timedelta(days=7),
        period_end=issue.period_end + timedelta(days=7),
        status="published",
        title="new",
    )
    Issue.objects.create(
        topic=issue.topic,
        period_start=issue.period_start - timedelta(days=7),
        period_end=issue.period_end - timedelta(days=7),
        status="draft",
    )
    client = APIClient()
    client.force_authenticate(admin)
    data = client.get("/api/v1/issues/editions/").data
    assert [row["id"] for row in data] == [newer.pk, issue.pk]


def test_empty_index_is_an_empty_list():
    response = APIClient().get("/api/v1/issues/editions/")
    assert response.status_code == 200 and response.data == []
