from datetime import timedelta

from core.models import FeaturedEdition, ItemAssessment
from core.services.importance import DIMENSIONS
from rest_framework.test import APIClient


def read():
    return APIClient().get("/api/v1/featured/").data["edition"]


def rate(issue, evidence=4):
    item = issue.items.get()
    item.analysis.importance = {
        "scores": {**dict.fromkeys(DIMENSIONS, 4), "evidence": evidence},
        "reasons": dict.fromkeys(DIMENSIONS, "source"),
    }
    item.analysis.save()
    return item


def test_auto_public_only(issue):
    item = rate(issue)
    result = read()
    assert [row["id"] for row in result["entries"]] == [item.pk]
    assert "assessment" not in result["entries"][0]
    assert not ItemAssessment.objects.exists() and not FeaturedEdition.objects.exists()
    issue.status = "draft"
    issue.save()
    assert read() is None


def test_low_evidence_and_titles(issue):
    rate(issue, 2)
    assert read() is None
    item = rate(issue)
    item.snapshot["content_state"] = "title_only"
    item.save()
    assert read() is None


def test_new_week_beats_previous_manual_and_same_week_respects_manual(issue):
    rate(issue)
    edition = FeaturedEdition.objects.create(
        period_start=issue.period_start - timedelta(days=7),
        period_end=issue.period_start,
        status="published",
    )
    assert read()["entries"]
    edition.period_start = issue.period_start
    edition.period_end = issue.period_end
    edition.save()
    assert read()["id"] == edition.pk
