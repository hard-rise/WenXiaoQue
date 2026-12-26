import hashlib
import json
from datetime import timedelta

import httpx
from django.conf import settings
from django.utils import timezone

from core.models import Analysis, Article, Topic

from .budgets import BudgetStopped, reserve, settle
from .content_quality import usable_content
from .horizon import PROMPT_VERSION, parse_analysis, prompts, rewrite_prompt
from .reading import CopyProblem
from .screening import relevant


def request_payload(system, user):
    payload = {
        "model": settings.AI_MODEL,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "max_tokens": settings.AI_MAX_OUTPUT_TOKENS,
        "response_format": {"type": "json_object"},
    }
    if settings.AI_PROVIDER == "deepseek":
        payload["thinking"] = {"type": "enabled" if settings.AI_THINKING else "disabled"}
        if settings.AI_THINKING:
            payload["reasoning_effort"] = settings.AI_REASONING_EFFORT
        else:
            payload["temperature"] = 0.1
    else:
        payload.update(temperature=0.1, enable_thinking=False)
    return payload


def complete(run, stage, system, user, analysis=None):
    call = reserve(run, stage, system, user, analysis)
    run.heartbeat_at = timezone.now()
    run.save(update_fields=["heartbeat_at"])
    try:
        # Direct compatible HTTP call: no SDK retry or automatic model fallback.
        with httpx.Client(timeout=httpx.Timeout(settings.AI_TIMEOUT_SECONDS, connect=10)) as client:
            response = client.post(
                settings.AI_BASE_URL.rstrip("/") + "/chat/completions",
                headers={"Authorization": "Bearer " + settings.AI_API_KEY},
                json=request_payload(system, user),
            )
            response.raise_for_status()
            data = response.json()
        usage = data.get("usage") or {}
        incoming = usage.get("prompt_tokens")
        outgoing = usage.get("completion_tokens")
        if (
            isinstance(incoming, int)
            and isinstance(outgoing, int)
            and incoming >= 0
            and outgoing >= 0
        ):
            settle(call, incoming, outgoing)
        else:
            call.status = "unknown"
            call.save(update_fields=["status", "updated_at"])
        choice = data["choices"][0]
        if choice.get("finish_reason") == "length":
            raise ValueError("model_output_truncated")
        content = choice["message"].get("content")
        if not isinstance(content, str) or not content.strip():
            raise ValueError("model_final_answer_missing")
        # Only use the final answer; private model reasoning is not a report.
        return content
    except Exception as exc:
        call.refresh_from_db()
        call.status = "unknown" if call.input_tokens is None else "failed"
        call.error = type(exc).__name__
        call.save(update_fields=["status", "error", "updated_at"])
        raise


def analyze_copy(run, row, system, user, *, publication_status):
    raw = complete(run, "analyze", system, user, row)
    try:
        return parse_analysis(raw, publication_status=publication_status)
    except CopyProblem as problem:
        # Retry only an invalid final copy, never an ambiguous network failure.
        revision = complete(run, "rewrite", rewrite_prompt(problem), user, row)
        return parse_analysis(raw, publication_status=publication_status, revision=revision)


def source_allows_topic(article, topic):
    assigned = {t.pk for source in article.sources.all() for t in source.topics.all()}
    # Old imports without source-topic metadata still use textual screening.
    return not assigned or topic.pk in assigned


def fingerprint(article, topic):
    payload = {
        "article": article.pk,
        "content": article.content_hash,
        "title": article.title,
        "state": article.content_state,
        "publication": article.publication_status,
        "topic": topic.pk,
        "version": topic.version,
        "config": topic.config,
        "model": settings.AI_MODEL,
        "base_url": settings.AI_BASE_URL,
        "prompt": PROMPT_VERSION,
        "max_chars": settings.AI_SOURCE_MAX_CHARS,
        "temperature": 0.1,
        "max_tokens": settings.AI_MAX_OUTPUT_TOKENS,
        "provider": settings.AI_PROVIDER,
        "thinking": settings.AI_THINKING,
        "reasoning_effort": settings.AI_REASONING_EFFORT,
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def candidate_buckets(topics, period_filter, article_ids=None):
    # Stream recent articles once, cap each topic AFTER screening, not the global pool.
    buckets = {t.pk: [] for t in topics}
    if not buckets:
        return buckets
    if article_ids is not None:
        period_filter = {**period_filter, "pk__in": article_ids}
    rows = (
        Article.objects.filter(**period_filter)
        .exclude(content_state="title_only")
        .exclude(content="")
        .prefetch_related("sources__topics")
        .order_by("-effective_at", "-pk")
    )
    for article in rows.iterator(chunk_size=200):
        if not usable_content(article.content, article.title):
            continue
        for topic in topics:
            if (
                len(buckets[topic.pk]) < 200
                and source_allows_topic(article, topic)
                and (article_ids is not None or relevant(article, topic))
            ):
                buckets[topic.pk].append(article)
        if all(len(bucket) >= 200 for bucket in buckets.values()):
            break
    return buckets


def analyze(run):
    topics = list(
        Topic.objects.filter(
            enabled=True, **({"pk": run.topic_id} if run.topic_id else {})
        ).order_by("id")
    )
    now = timezone.localtime()
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    used = set(Analysis.objects.filter(created_at__gte=day).values_list("article_id", flat=True))
    if run.params.get("week_start"):
        from .periods import run_period

        start, end, cutoff = run_period(run)
        period_filter = {"effective_at__gte": start, "effective_at__lt": cutoff}
    else:
        period_filter = {"effective_at__gte": timezone.now() - timedelta(days=14)}
    # Rotate topics for fair coverage; optional legacy daily limits are separate from the weekly budget.
    if topics:
        offset = now.date().toordinal() % len(topics)
        topics = topics[offset:] + topics[:offset]
    buckets = candidate_buckets(topics, period_filter, run.params.get("article_ids"))
    analyzed = 0
    cached = 0
    failed = 0
    connection_failures = 0
    # Round robin across topics so the company feed cannot starve mathematics.
    per_topic = {t.slug: 0 for t in topics}
    while any(buckets.values()):
        for topic in topics:
            if not buckets[topic.pk]:
                continue
            article = buckets[topic.pk].pop(0)
            key = fingerprint(article, topic)
            if Analysis.objects.filter(cache_key=key).exists():
                cached += 1
                continue
            if (
                settings.AI_DAILY_ARTICLES
                and article.pk not in used
                and len(used) >= settings.AI_DAILY_ARTICLES
            ):
                continue
            used.add(article.pk)
            row = Analysis.objects.create(
                article=article,
                topic=topic,
                run=run,
                fingerprint=key,
                model=settings.AI_MODEL,
                prompt_version=PROMPT_VERSION,
                topic_version=topic.version,
                input_snapshot={
                    "title": article.title,
                    "content": article.content[: settings.AI_SOURCE_MAX_CHARS],
                    "state": article.content_state,
                    "publication_status": article.publication_status,
                    "published_at": article.published_at.isoformat()
                    if article.published_at
                    else None,
                    "url": article.url,
                    "truncated": len(article.content) > settings.AI_SOURCE_MAX_CHARS,
                    "topic_config": topic.config,
                },
            )
            try:
                system, user = prompts(article, topic)
                result = analyze_copy(
                    run, row, system, user, publication_status=article.publication_status
                )
                row.score = result.score
                row.importance = result.importance
                row.reason = result.reason
                row.summary = result.summary
                row.quick_summary = result.quick_summary
                row.tags = result.tags
                row.status = "succeeded"
                row.cache_key = key
                row.save()
                analyzed += 1
                per_topic[topic.slug] += 1
                connection_failures = 0
            except BudgetStopped as exc:
                row.status = "budget_stopped"
                row.save()
                return {
                    "analyzed": analyzed,
                    "cache_hits": cached,
                    "failed": failed,
                    "partial": True,
                    "topics": per_topic,
                    "budget_stopped": str(exc),
                }
            except Exception as exc:
                row.status = "failed"
                row.reason = exc.hint if isinstance(exc, CopyProblem) else type(exc).__name__
                row.save()
                failed += 1
                connection_failures = (
                    connection_failures + 1
                    if isinstance(
                        exc, (httpx.TimeoutException, httpx.NetworkError, httpx.ProxyError)
                    )
                    else 0
                )
                if connection_failures >= 3:
                    return {
                        "analyzed": analyzed,
                        "cache_hits": cached,
                        "failed": failed,
                        "partial": True,
                        "topics": per_topic,
                        "model_unavailable": True,
                        "note": "模型接口连续3次连接或读取失败；已停止本轮分析，未自动重试。原始内容和费用预留保留。",
                    }
    return {
        "analyzed": analyzed,
        "cache_hits": cached,
        "failed": failed,
        "partial": bool(failed),
        "topics": per_topic,
    }
