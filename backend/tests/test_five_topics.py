import json
from copy import deepcopy
from datetime import timedelta
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch

import httpx
import pytest
from core.models import Analysis, Article, Delivery, Issue, Run, Source, Subscription, Topic
from core.services.ai import analyze, candidate_buckets
from core.services.collection import collect_source, entry_record, upsert_article
from core.services.content_quality import valid_page
from core.services.issues import generate_issue, publish_issue
from core.services.mail import deliver_issue
from core.services.periods import previous_week
from core.services.screening import matches, relevant_text
from core.services.topic_catalog import LEGACY_TOPICS, SOURCES, TOPICS
from django.core import mail
from django.core.management import CommandError, call_command
from django.utils import timezone
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db


def seed():
    call_command("seed_sources", stdout=StringIO())
    return {t.slug: t for t in Topic.objects.all()}


def test_seed_preserves_overrides_disabled_feeds_and_existing_subscriptions(user):
    old = Topic.objects.create(slug="ai-math", **deepcopy(LEGACY_TOPICS["ai-math"]))
    Subscription.objects.create(user=user, topic=old)
    company = Topic.objects.create(
        slug="ai-industry", name="编辑的名称", config={"keyword_groups": [["custom"]]}
    )
    stopped = Source.objects.create(name="Stopped", url=SOURCES[0][1], enabled=False)
    stopped.topics.set([old])  # A custom mapping must not be replaced.
    seed()
    old.refresh_from_db()
    assert old.version == 2 and old.config["screening_version"] == 2
    company.refresh_from_db()
    assert company.name == "编辑的名称" and company.config == {"keyword_groups": [["custom"]]}
    assert Subscription.objects.count() == 1 and Subscription.objects.get().topic_id == old.pk
    seed()
    old.refresh_from_db()
    assert old.version == 2 and Topic.objects.count() == 5 and Source.objects.count() == 11
    stopped.refresh_from_db()
    assert not stopped.enabled and list(stopped.topics.all()) == [old]


@pytest.mark.parametrize(
    "slug,positive,negative",
    [
        (
            "ai-industry",
            "OpenAI releases a new AI product",
            "OpenAI researchers study social behaviour",
        ),
        ("ai-industry", "人工智能公司推出大模型新版本", "公司发布年度办公用品采购计划"),
        (
            "ai-math",
            "AI discovers a mathematical theorem",
            "Mathematicians prove a theorem about geometry",
        ),
        ("ai-math", "大模型辅助数学定理证明", "新形式化器处理一般软件接口"),
        (
            "ai-medicine",
            "Machine learning improves medical imaging diagnosis",
            "Medical study of patient recovery after surgery",
        ),
        ("ai-medicine", "人工智能辅助药物筛选研究", "医院发布普通流感防护新闻"),
        (
            "ai-computing",
            "LLM inference optimization for coding agents",
            "PHP security vulnerability fixed in software update",
        ),
        ("ai-computing", "大模型训练框架提升推理性能", "编程课程采用新的教学教材"),
        (
            "ai-education",
            "AI tutoring improves student feedback",
            "University announces new student sports facilities",
        ),
        ("ai-education", "大模型用于课堂教学反馈", "学校招收新一届数学专业学生"),
    ],
)
def test_five_domains_require_ai_and_domain(slug, positive, negative):
    topic = SimpleNamespace(**next(s for s in TOPICS if s["slug"] == slug))
    assert relevant_text(positive, "", topic)
    assert not relevant_text(negative, "", topic)


def test_english_boundaries_do_not_match_ai_inside_other_words():
    assert not matches("a clinical trial and plain rainfall forecast", "ai")
    assert not matches("formal verification", "ai")
    assert matches("ai-assisted diagnosis", "ai")


def test_content_field_can_be_title_metadata_not_article(source):
    title = "Artificial intelligence model for pancreatic cancer prediction"
    record = entry_record(
        {
            "title": title,
            "link": "https://www.nature.com/articles/example",
            "content": [
                {
                    "value": "npj Digital Medicine, Published online: 23 November 2026; doi:10.1038/example "
                    + title
                }
            ],
        },
        source,
    )
    assert record["content_state"] == "title_only"
    assert not record["metadata"]["usable_content"]
    assert not valid_page(
        "<title>Client Challenge</title><p>" + "security check " * 100 + "</p>",
        "security check " * 100,
        title,
    )
    record = entry_record(
        {
            "title": "AI medical study",
            "link": "https://arxiv.org/abs/1234",
            "content": [
                {"value": "<p>AI medical research with experimental limitations. </p>" * 25}
            ],
        },
        source,
    )
    assert record["content_state"] == "summary" and record["publication_status"] == "preprint"


def parsed(entries):
    return SimpleNamespace(bozo=False, entries=entries)


def entry(number, relevant=True):
    return {
        "title": f"AI mathematical theorem {number}"
        if relevant
        else f"Ordinary traffic survey {number}",
        "link": f"https://example.org/{number}",
        "published": timezone.now().isoformat(),
        "summary": (
            "An LLM assists mathematical proof and explains the evaluation conditions. "
            if relevant
            else "A local traffic study discusses commuting patterns and road closures. "
        )
        * 8,
    }


def test_prefilter_before_fifty_entry_cap_and_repeat_collection(source, settings, tmp_path):
    settings.RUNTIME_ROOT = tmp_path
    rows = [entry(i, False) for i in range(70)] + [entry(71), entry(72)]
    with (
        patch("core.services.collection.fetch", return_value=b"feed"),
        patch("core.services.collection.feedparser.parse", return_value=parsed(rows)),
    ):
        first = collect_source(source)
        second = collect_source(source)
    assert first["count"] == first["usable"] == first["created"] == 2
    assert second["created"] == 0 and Article.objects.count() == 2


def test_title_only_extracts_and_challenge_never_enters_analysis(source, settings, tmp_path):
    settings.RUNTIME_ROOT = tmp_path
    source.extract_full = True
    e = entry(1)
    e.pop("summary")
    html = b"<html><title>AI mathematical theorem 1</title><article>AI mathematical research</article></html>"
    with (
        patch("core.services.collection.fetch", side_effect=[b"feed", html]),
        patch("core.services.collection.feedparser.parse", return_value=parsed([e])),
        patch(
            "core.services.collection.trafilatura.extract",
            return_value="An LLM assists mathematical research and proof conditions. " * 30,
        ),
    ):
        assert collect_source(source)["usable"] == 1
    assert Article.objects.get().content_state == "full"
    e = entry(2)
    e.pop("summary")
    e["title"] = "LLM mathematical proof 2"
    with (
        patch(
            "core.services.collection.fetch",
            side_effect=[b"feed", b"<title>Client Challenge</title>"],
        ),
        patch("core.services.collection.feedparser.parse", return_value=parsed([e])),
        patch(
            "core.services.collection.trafilatura.extract",
            return_value="Please complete the security check. " * 30,
        ),
    ):
        assert collect_source(source)["usable"] == 0
    assert Article.objects.get(url=e["link"]).content_state == "title_only"


def test_probe_requires_explicit_enabling_and_holds_nature():
    seed()
    with pytest.raises(CommandError):
        call_command("probe_sources", enable_successful=True, stdout=StringIO())
    source = Source.objects.get(url="https://www.nature.com/npjdigitalmed.rss")
    with patch(
        "core.management.commands.probe_sources.collect_source",
        return_value={"usable": 1, "count": 1},
    ):
        call_command(
            "probe_sources", source_id=[source.pk], enable_successful=True, stdout=StringIO()
        )
    source.refresh_from_db()
    assert not source.enabled


def make_article(source, name, title, when):
    return upsert_article(
        source,
        {
            "url": f"https://example.org/{name}",
            "title": title,
            "content": (title + ". Authors report experimental conditions and limitations. ") * 15,
            "content_state": "summary",
            "published_at": when,
        },
    )[0]


def test_busy_global_pool_cannot_hide_another_topic():
    topics = seed()
    rare = Source.objects.get(url=SOURCES[8][1])
    now = timezone.now()
    target = make_article(rare, "medical", "AI medical diagnosis study", now - timedelta(days=2))
    rows = []
    for i in range(410):
        rows.append(
            Article(
                url=f"https://example.org/busy{i}",
                url_hash=f"{i:064x}",
                title="OpenAI releases AI product",
                content="OpenAI releases AI product. The report explains experimental conditions and technical limitations. "
                * 20,
                content_hash="a" * 64,
                content_state="summary",
                effective_at=now,
            )
        )
    Article.objects.bulk_create(rows)
    buckets = candidate_buckets(
        list(topics.values()), {"effective_at__gte": now - timedelta(days=14)}
    )
    assert target in buckets[topics["ai-medicine"].pk]
    assert len(buckets[topics["ai-industry"].pk]) == 200


MODEL_RESULT = json.dumps(
    {
        "score": 8,
        "quick_summary": "作者报告 AI 辅助分析的新进展。",
        "summary": "研究采用限定样本进行评估，实际效果仍需进一步验证。",
        "reason": "与主题相关",
        "tags": [],
    }
)


def test_unavailable_provider_stops_after_three_failures(source, topic):
    start, _ = previous_week()
    for i in range(8):
        make_article(
            source,
            f"unavailable{i}",
            "LLM mathematical proof",
            start + timedelta(days=1, minutes=i),
        )
    run = Run.objects.create(
        kind="analyze", topic=topic, params={"week_start": start.date().isoformat()}
    )
    with patch(
        "core.services.ai.complete", side_effect=httpx.ConnectTimeout("offline")
    ) as provider:
        result = analyze(run)
    assert result["model_unavailable"] and result["partial"]
    assert result["failed"] == provider.call_count == 3
    assert Analysis.objects.filter(run=run, status="failed").count() == 3


def test_five_topics_share_daily_budget_and_rotate(settings):
    topics = seed()
    start, _ = previous_week()
    titles = [
        "OpenAI releases AI product",
        "AI mathematical theorem",
        "AI medical diagnosis",
        "AI coding inference",
        "AI tutoring students",
    ]
    for topic, title in zip(topics.values(), titles):
        s = Source.objects.create(name=topic.slug, url=f"https://example.org/{topic.slug}/feed")
        s.topics.set([topic])
        for i in range(3):
            make_article(s, f"{topic.slug}{i}", title, start + timedelta(days=1, minutes=i))
    settings.AI_DAILY_ARTICLES = 8
    run = Run.objects.create(kind="analyze", params={"week_start": start.date().isoformat()})
    with patch("core.services.ai.complete", return_value=MODEL_RESULT) as model:
        report = analyze(run)
    assert report["analyzed"] == model.call_count == 8
    assert all(count >= 1 for count in report["topics"].values())
    expected = list(topics.values())
    offset = timezone.localdate().toordinal() % 5
    assert Analysis.objects.filter(run=run).earliest("id").topic_id == expected[offset].pk
    with patch("core.services.ai.complete") as model:
        assert analyze(run)["analyzed"] == 0
        model.assert_not_called()


def test_catalog_labels_pending_state_and_new_topic_delivery(user):
    topics = seed()
    client = APIClient()
    names = {x["id"]: x["label"] for x in client.get("/api/v1/content-labels/").data["labels"]}
    assert names["math"] == "AI 与数学" and names["medicine"] == "AI 与医疗"
    assert names["computing"] == "AI 与计算机技术"
    public = client.get("/api/v1/topics/").data["results"]
    assert len(public) == 5 and all(not t["has_published_issue"] for t in public)
    medical = topics["ai-medicine"]
    client.force_login(user)
    assert (
        client.post(
            "/api/v1/me/subscriptions/", {"topic": medical.pk, "active": True}, format="json"
        ).status_code
        == 201
    )
    source = Source.objects.get(url=SOURCES[8][1])
    start, _ = previous_week()
    make_article(source, "medical-end-to-end", "AI medical diagnosis", start + timedelta(days=1))
    run = Run.objects.create(
        kind="analyze", topic=medical, params={"week_start": start.date().isoformat()}
    )
    with patch("core.services.ai.complete", return_value=MODEL_RESULT):
        assert analyze(run)["analyzed"] == 1
    generated = generate_issue(
        Run.objects.create(
            kind="generate", topic=medical, params={"week_start": start.date().isoformat()}
        )
    )
    issue = Issue.objects.get(pk=generated["issue_id"])
    assert issue.status == "draft" and Delivery.objects.count() == 0
    assert client.get(f"/api/v1/issues/{issue.pk}/").status_code == 404
    publish_issue(issue.pk)
    assert deliver_issue(issue.pk)["simulated"] == 1 and len(mail.outbox) == 1
    assert "AI 与医疗" in mail.outbox[0].subject
    assert deliver_issue(issue.pk)["simulated"] == 0
    assert client.get(f"/api/v1/topics/{medical.pk}/").data["has_published_issue"]
