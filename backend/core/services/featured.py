from django.db import transaction
from django.utils import timezone

from core.models import FeaturedEdition, FeaturedEntry, Issue, ItemAssessment

from .importance import normalize_assessment, total_score
from .periods import issue_period
from .presentation import index_issue


def candidates(start):
    issues = Issue.objects.filter(status="published", period_start=start).prefetch_related("items")
    rows = []
    for issue in issues:
        # Explicit administrative preparation only. Public GETs do not write indexes.
        index_issue(issue)
        rows.extend(issue.items.select_related("reading", "analysis", "issue__topic"))
    return rows


def select_items(rows):
    eligible = []
    for item in rows:
        assessment = ItemAssessment.objects.filter(item=item).first()
        if not assessment or assessment.excluded or assessment.total < 60:
            continue
        if assessment.scores.get("evidence", 0) < 3:
            continue
        if assessment.reviewed_digest != item.reading.digest or not item.reading.data.get(
            "structured"
        ):
            continue
        if item.snapshot.get("content_state") == "title_only":
            continue
        eligible.append((item, assessment))
    return rank_distinct(eligible)


def automatic_items(rows):
    return [item for item, _ in scored_items(rows)]


def scored_items(rows, *, weekly=False):
    eligible = []
    for item in rows:
        if (
            not hasattr(item, "reading")
            or not item.reading.data.get("structured")
            or not item.reading.data.get("brief")
            or not item.snapshot.get("url")
            or item.snapshot.get("content_state") == "title_only"
        ):
            continue
        if hasattr(item, "assessment"):
            review = item.assessment
            if (weekly and not review.excluded and review.total >= 60
                    and review.scores.get("evidence", 0) >= 3
                    and review.reviewed_digest == item.reading.digest):
                eligible.append((item, review))
            continue
        value = item.analysis.importance
        if not isinstance(value, dict) or not all(
            isinstance(value.get(k), dict) for k in ("scores", "reasons")
        ):
            continue
        checked = normalize_assessment(value)
        score = total_score(checked)
        if score < 60 or checked["scores"]["evidence"] < 3:
            continue
        # Ranking only. Never persist an AI suggestion as a human review.
        key = "".join(item.article.title.casefold().split()) or str(item.article_id)
        suggestion = ItemAssessment(scores=checked["scores"], total=score, event_key=key)
        eligible.append((item, suggestion))
    return rank_distinct(eligible, limit=None if weekly else 5)


def rank_distinct(eligible, limit=5):
    eligible.sort(
        key=lambda pair: (
            -pair[1].total,
            -pair[1].scores.get("evidence", 0),
            -pair[1].scores.get("impact", 0),
            -(pair[0].article.effective_at.timestamp()),
            pair[0].id,
        )
    )
    chosen, events, urls, articles = [], set(), set(), set()
    for item, assessment in eligible:
        sources = {s.get("url") for s in item.snapshot.get("sources", []) if s.get("url")}
        sources.add(item.snapshot.get("url"))
        if (
            assessment.event_key in events
            or item.article_id in articles
            or urls.intersection(sources)
        ):
            continue
        events.add(assessment.event_key)
        articles.add(item.article_id)
        urls.update(sources)
        chosen.append((item, assessment))
        if len(chosen) == limit:
            break
    return chosen


def prepare_edition(week, *, allow_current=False):
    start, end = issue_period(week, allow_current=allow_current)
    with transaction.atomic():
        edition, _ = FeaturedEdition.objects.get_or_create(
            period_start=start, defaults={"period_end": end}
        )
        edition = FeaturedEdition.objects.select_for_update().get(pk=edition.pk)
        if edition.status == "published":
            raise ValueError("已发布精选不能重建；请处理新的周期。")
        picked = select_items(candidates(start))
        edition.entries.all().delete()
        for position, (item, assessment) in enumerate(picked, 1):
            fields = [
                x
                for x in item.reading.labels
                if x
                in {"math", "company", "computing", "medicine", "education", "science", "industry"}
            ]
            FeaturedEntry.objects.create(
                edition=edition,
                item=item,
                position=position,
                cover=fields[0] if fields else "computing",
                assessment_snapshot={
                    "scores": assessment.scores,
                    "reasons": assessment.reasons,
                    "total": total_score(
                        {"scores": assessment.scores, "reasons": assessment.reasons}
                    ),
                    "reason": assessment.reason,
                    "event_key": assessment.event_key,
                    "reading_digest": item.reading.digest,
                    "assessment_updated_at": assessment.updated_at.isoformat(),
                },
            )
        edition.save()
    return edition


def publish_edition(pk):
    with transaction.atomic():
        edition = FeaturedEdition.objects.select_for_update().get(pk=pk)
        if edition.status == "published":
            return edition
        entries = list(
            edition.entries.select_related("item__reading", "item__issue", "item__assessment")
        )
        if not entries:
            raise ValueError("没有符合门槛的条目，不能发布空精选。")
        for entry in entries:
            a = entry.item.assessment
            if (
                entry.item.issue.status != "published"
                or a.excluded
                or a.total < 60
                or a.scores.get("evidence", 0) < 3
                or entry.item.reading.digest != entry.assessment_snapshot["reading_digest"]
                or a.updated_at.isoformat() != entry.assessment_snapshot["assessment_updated_at"]
            ):
                raise ValueError("内容或评价已变化，请重新生成精选并审核。")
        edition.status = "published"
        edition.published_at = timezone.now()
        edition.save()
        return edition
