from unittest.mock import patch

import pytest
from core.models import Analysis, Run
from core.services.ai import analyze
from core.services.periods import previous_week
from rest_framework.test import APIClient
from tests.test_analysis_periods import MODEL_RESULT, add_article

pytestmark = pytest.mark.django_db


def test_editor_selection_preserves_quality_period_cache_and_permissions(
    source, topic, admin, user
):
    start, end = previous_week()
    selected = add_article(source, "editor-selected", start)
    # Editors can nominate a real article which simple keyword screening missed.
    selected.title = "New research"
    selected.content = "Methods for checking proofs and theorem statements. " * 20
    selected.save()
    add_article(source, "not-selected", start)
    outside = add_article(source, "outside-period", end)
    empty = add_article(source, "empty", start)
    empty.content_state = "title_only"
    empty.content = ""
    empty.save()
    client = APIClient()
    payload = {
        "kind": "analyze",
        "topic": topic.pk,
        "week_start": start.date().isoformat(),
        "article_ids": [selected.pk, outside.pk, empty.pk],
    }
    client.force_authenticate(user)
    assert client.post("/api/v1/admin/runs/", payload).status_code == 403
    client.force_authenticate(admin)
    response = client.post("/api/v1/admin/runs/", payload, format="json")
    assert response.status_code == 202
    run = Run.objects.get(pk=response.data["id"])
    with patch("core.services.ai.complete", return_value=MODEL_RESULT) as model:
        assert analyze(run)["analyzed"] == 1
        assert model.call_count == 1
    assert list(Analysis.objects.filter(run=run).values_list("article_id", flat=True)) == [
        selected.pk
    ]
    with patch("core.services.ai.complete") as model:
        assert analyze(run)["cache_hits"] == 1
        model.assert_not_called()
    for change in [
        {"article_ids": []},
        {"article_ids": [selected.pk, selected.pk]},
        {"article_ids": [99999999]},
        {"kind": "collect"},
    ]:
        assert (
            client.post("/api/v1/admin/runs/", {**payload, **change}, format="json").status_code
            == 400
        )
