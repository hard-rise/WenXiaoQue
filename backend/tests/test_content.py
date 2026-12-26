from datetime import datetime, timezone
from unittest.mock import patch

import pytest
from core.models import Article, ArticleSource, Run
from core.services.ai import fingerprint, relevant
from core.services.collection import canonical_url, collect_all, entry_record, upsert_article
from core.services.issues import duplicate_groups, generate_issue, previous_week, publish_issue
from django.db import IntegrityError, transaction

pytestmark = pytest.mark.django_db


def test_repeat_import_and_keep_full_text(source):
    row = {
        "url": "https://EXAMPLE.org/story?a=1#section",
        "title": "Test",
        "content": "long full text",
        "content_state": "full",
    }
    a, new = upsert_article(source, row)
    assert new
    row.update(content="short", content_state="summary")
    b, new = upsert_article(source, row)
    assert not new and a.pk == b.pk and b.content == "long full text"
    assert Article.objects.count() == ArticleSource.objects.count() == 1
    assert canonical_url("https://example.org/story?a=2") != a.url


def test_missing_date_and_title_only_are_visible(source):
    record = entry_record({"link": "https://example.org/a", "title": "No body"}, source)
    a, _ = upsert_article(source, record)
    assert (
        a.published_at is None and a.time_basis == "collected" and a.content_state == "title_only"
    )


def test_preprint_is_not_full_paper(source):
    r = entry_record(
        {
            "link": "https://arxiv.org/abs/1234",
            "title": "LLM proof",
            "summary": "The authors report an experiment with a limited dataset and describe the method, evaluation protocol and unresolved limitations.",
        },
        source,
    )
    assert r["publication_status"] == "preprint" and r["content_state"] == "summary"


def test_one_source_failure_does_not_abort(source):
    from core.models import Source

    other = Source.objects.create(name="Bad", url="https://other.example/feed", enabled=True)
    source.enabled = True
    source.save()
    run = Run.objects.create(kind="collect")
    with patch(
        "core.services.collection.collect_source", side_effect=[{"count": 3}, TimeoutError()]
    ):
        report = collect_all(run)
    assert report["partial"] and report["sources"][0]["count"] == 3
    other.refresh_from_db()
    assert other.last_error == "TimeoutError"


def test_math_requires_both_ai_and_math(article, topic):
    assert relevant(article, topic)
    article.title = "A proof"
    article.content = "Classical mathematical result"
    assert not relevant(article, topic)


def test_changing_content_or_topic_invalidates_cache(article, topic):
    first = fingerprint(article, topic)
    topic.config = {"keyword_groups": [], "policy": "changed"}
    assert fingerprint(article, topic) != first
    topic.refresh_from_db()
    article.content_state = "full"
    assert fingerprint(article, topic) != first


def test_week_boundary_uses_beijing():
    start, end = previous_week(datetime(2026, 10, 4, 16, 0, tzinfo=timezone.utc))
    assert start.isoformat() == "2026-09-28T00:00:00+08:00"
    assert end.isoformat() == "2026-10-05T00:00:00+08:00"


def test_published_snapshot_is_immutable(issue, article):
    old = issue.items.get().snapshot
    article.title = "Changed source"
    article.save()
    run = Run.objects.create(kind="generate", topic=issue.topic)
    assert generate_issue(run)["unchanged"]
    assert issue.items.get().snapshot == old
    assert publish_issue(issue.pk).pk == issue.pk


def test_empty_issue_not_publishable(topic):
    run = Run.objects.create(kind="generate", topic=topic)
    result = generate_issue(run)
    assert result["status"] == "empty"
    with pytest.raises(ValueError):
        publish_issue(result["issue_id"])


def test_dedup_indices_and_overlap():
    assert duplicate_groups('{"duplicates":[[1,0]]}', 3) == [[0, 1]]
    for text in (
        '{"duplicates":[[0,3]]}',
        '{"duplicates":[[0,1],[1,2]]}',
        '{"duplicates":[[true,1]]}',
    ):
        with pytest.raises(ValueError):
            duplicate_groups(text, 3)


def test_mysql_foreign_key_rejects_bad_reference(source):
    with pytest.raises(IntegrityError), transaction.atomic():
        ArticleSource.objects.create(source=source, article_id=999999)
