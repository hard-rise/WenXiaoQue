import hashlib
import json
import re
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from core.models import Analysis, Article, Delivery, Issue, IssueItem, Source, Subscription

from .ai import complete, fingerprint, source_allows_topic
from .content_labels import normalize_labels
from .horizon import dedup_prompts, parse_json_response
from .periods import previous_week as previous_week
from .periods import run_period
from .reading import SOURCE_NOTES, CopyProblem, check_source_note


def issue_revision(issue):
    """Content also participates: timestamp precision alone is not a revision."""
    state = {
        "title": issue.title,
        "body": issue.body,
        "status": issue.status,
        "updated_at": issue.updated_at.isoformat(),
        "items": [{"id": x.pk, "position": x.position, "snapshot": x.snapshot} for x in issue.items.all()],
    }
    return hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()


def require_revision(issue, expected):
    if not expected or expected != issue_revision(issue):
        from rest_framework.exceptions import ValidationError

        raise ValidationError("稿件已变化或没有版本。请先复制本地修改，再重新打开最新草稿。")


def render_issue_body(snapshots):
    blocks = []
    for position, snapshot in enumerate(snapshots, 1):
        quick = snapshot.get("quick_summary", "").strip()
        quick_line = f"速读：{quick}\n" if quick else ""
        # New reader reports already include useful implications and caveats.
        # The scoring rationale stays available to editors in the snapshot.
        rationale = "" if quick else f"关注点：{snapshot['relevance']}\n"
        text = (
            f"{position}. {snapshot['title']}\n{quick_line}{snapshot['summary']}\n"
            f"{rationale}原文：{snapshot['url']}"
        )
        note = SOURCE_NOTES.get(snapshot.get("publication_status"))
        if note:
            text += "\n" + note.line
        blocks.append(text)
    return "\n\n".join(blocks)


def with_cutoff(issue, body):
    note = issue.coverage.get("note", "")
    if not note or not body.strip():
        return body
    rest = "\n".join(x for x in body.splitlines() if x.strip() != note).strip()
    return (note + "\n\n" + rest).strip()


def save_draft(issue, snapshots, *, intro="", retained=None):
    """Caller locks the draft. Keep the published text and reading index together."""
    from .presentation import index_issue

    snapshots = list(snapshots)
    if retained is None:
        body = render_issue_body(snapshots)
    else:
        body = "\n\n".join(f"{pos}. {text}" for pos, text in enumerate(retained, 1))
    combined = "\n\n".join(x for x in [intro.strip(), body] if x)
    issue.body = with_cutoff(issue, combined) if body else ""
    issue.status = "draft" if body else "empty"
    issue.coverage = {**issue.coverage, "selected_count": len(snapshots)}
    issue.save()
    index_issue(issue)


def adjust_card(pk, expected, data, *, remove=False):
    from rest_framework.exceptions import ValidationError

    issue = Issue.objects.select_for_update().get(pk=pk)
    if issue.status != "draft":
        raise ValidationError("仅允许调整未发布的草稿。")
    require_revision(issue, expected)
    items = list(issue.items.all())
    item = next((row for row in items if row.pk == data["item_id"]), None)
    if not item:
        raise ValidationError("条目不属于这期周刊。")
    parts = re.split(r"(?m)^(\d+)[.、][ \t]+", issue.body)
    if parts[1::2] != [str(n + 1) for n in range(len(items))]:
        raise ValidationError("正文编号与条目不一致，请在整稿编辑中调整，原文已保留。")
    intro = parts[0]
    retained = [text.rstrip() for text in parts[2::2]]
    position = items.index(item)
    if remove:
        retained.pop(position)
        items.remove(item)
        item.delete()
    else:
        try:
            check_source_note(
                item.snapshot.get("publication_status"), data.get("quick_summary"), data["summary"]
            )
        except CopyProblem as exc:
            raise ValidationError({exc.field: exc.hint}) from exc
        item.snapshot = {
            **item.snapshot,
            **{key: data[key] for key in ("title", "summary", "relevance")},
            "quick_summary": data.get("quick_summary", ""),
            "edited_at": timezone.now().isoformat(),
        }
        if "content_labels" in data:
            item.snapshot["content_labels"] = data["content_labels"]
        else:
            item.snapshot.pop("content_labels", None)
        item.save(update_fields=["snapshot"])
        retained[position] = render_issue_body([item.snapshot]).split(". ", 1)[1]
    save_draft(issue, (row.snapshot for row in items), intro=intro, retained=retained)
    return issue


def duplicate_groups(raw, count):
    result = parse_json_response(raw)
    if not isinstance(result, dict) or not isinstance(result.get("duplicates"), list):
        raise ValueError("invalid_dedup_result")
    used = set()
    groups = []
    for group in result["duplicates"]:
        if (
            not isinstance(group, list)
            or len(group) < 2
            or any(type(i) is not int or i < 0 or i >= count for i in group)
        ):
            raise ValueError("invalid_dedup_group")
        if len(set(group)) != len(group) or used.intersection(group):
            raise ValueError("overlapping_dedup_groups")
        ordered = sorted(group)
        used.update(group)
        groups.append(ordered)
    return groups


def generate_issue(run):
    if not run.topic_id:
        raise ValueError("topic_required")
    start, end, cutoff = run_period(run)
    replace = run.params.get("replace_draft", False)
    existing = Issue.objects.filter(topic=run.topic, period_start=start).first()
    if existing and (existing.status == "published" or not replace):
        return {"issue_id": existing.pk, "unchanged": True, "status": existing.status}
    expected_updated_at = run.params.get("expected_issue_updated_at")
    if existing and (
        (
            "expected_issue_updated_at" in run.params
            and existing.updated_at.isoformat() != expected_updated_at
        )
        or (
            "expected_issue_revision" in run.params
            and issue_revision(existing) != run.params["expected_issue_revision"]
        )
    ):
        return {
            "issue_id": existing.pk,
            "unchanged": True,
            "reason": "草稿已被编辑，保留现有内容。",
        }
    initial_revision = issue_revision(existing) if existing else None
    rows = (
        Analysis.objects.filter(
            topic=run.topic,
            status="succeeded",
            score__gte=6,
            article__effective_at__gte=start,
            article__effective_at__lt=cutoff,
        )
        .select_related("article")
        .order_by("-score", "-created_at")
    )
    seen = set()
    chosen = []
    for row in rows:
        if (
            row.article_id in seen
            or row.fingerprint != fingerprint(row.article, run.topic)
            or not source_allows_topic(row.article, run.topic)
        ):
            continue
        seen.add(row.article_id)
        chosen.append(row)
        if len(chosen) >= 20:
            break
    groups = []
    if len(chosen) > 1:
        system, user = dedup_prompts(chosen)
        groups = duplicate_groups(complete(run, "dedup", system, user), len(chosen))
    removed = {index for group in groups for index in group[1:]}
    group_map = {g[0]: g for g in groups}
    selected = [(i, row) for i, row in enumerate(chosen) if i not in removed][:5]
    snapshots = []
    for index, row in selected:
        related = [chosen[j] for j in group_map.get(index, [index])]
        snapshots.append(
            (
                row,
                {
                    "title": row.article.title,
                    "summary": row.summary,
                    "quick_summary": row.quick_summary,
                    "content_labels": normalize_labels(row.tags),
                    "relevance": row.reason,
                    "url": row.article.url,
                    "published_at": row.article.published_at.isoformat()
                    if row.article.published_at
                    else None,
                    "content_state": row.article.content_state,
                    "publication_status": row.article.publication_status,
                    "sources": [{"title": r.article.title, "url": r.article.url} for r in related],
                },
            )
        )
    coverage = {
        "candidate_count": len(chosen),
        "selected_count": len(selected),
        "dedup_groups": groups,
        "first_observed_at": str(
            Article.objects.order_by("created_at").values_list("created_at", flat=True).first()
            or ""
        ),
        "source_errors": list(
            Source.objects.filter(enabled=True).exclude(last_error="").values("name", "last_error")
        ),
        "cutoff_at": cutoff.isoformat(),
        "note": f"本期截稿：{timezone.localtime(cutoff):%Y年%m月%d日 %H:%M}。" if cutoff < end else "",
    }
    title = f"{run.topic.name}｜{start:%m.%d}—{end - timedelta(days=1):%m.%d}"
    with transaction.atomic():
        issue, created = Issue.objects.get_or_create(
            topic=run.topic, period_start=start, defaults={"period_end": end, "title": title}
        )
        issue = Issue.objects.select_for_update().get(pk=issue.pk)
        if (
            issue.status == "published"
            or (
                issue.pk == getattr(existing, "pk", None)
                and issue_revision(issue) != initial_revision
            )
            or (existing is None and not created)
        ):
            return {"issue_id": issue.pk, "unchanged": True, "reason": "刊物已更新，保留现有内容。"}
        issue.items.all().delete()
        for position, (row, snapshot) in enumerate(snapshots, 1):
            IssueItem.objects.create(
                issue=issue, article=row.article, analysis=row, position=position, snapshot=snapshot
            )
        issue.title = title
        issue.coverage = coverage
        save_draft(issue, (snapshot for _, snapshot in snapshots))
    return {"issue_id": issue.pk, "items": len(selected), "status": issue.status}


def recipients(issue):
    return Subscription.objects.filter(
        topic_id=issue.topic_id, active=True, user__is_active=True,
        user__email_verified=True, user__mail_enabled=True,
    )


def publish_issue(issue_id, *, recipient_ids=None):
    with transaction.atomic():
        issue = Issue.objects.select_for_update().get(pk=issue_id)
        if issue.status == "published":
            return issue
        if issue.status != "draft" or not issue.items.exists() or not issue.body.strip():
            raise ValueError("空刊或未完成的草稿不能发布。")
        for item in issue.items.select_related("analysis"):
            if (
                item.analysis.article_id != item.article_id
                or item.analysis.topic_id != issue.topic_id
            ):
                raise ValueError("条目与分析所属主题不一致。")
            if not item.snapshot.get("url") or not item.snapshot.get("summary"):
                raise ValueError("缺少来源或摘要。")
        from .jobs import enqueue
        from .presentation import index_issue

        index_issue(issue)
        issue.status = "published"
        issue.published_at = timezone.now()
        issue.save()
        users = recipients(issue).values_list("user_id", flat=True) if recipient_ids is None else recipient_ids
        Delivery.objects.bulk_create(
            [Delivery(issue=issue, user_id=pk) for pk in users], ignore_conflicts=True
        )
        enqueue(
            "deliver", params={"issue_id": issue.pk}, schedule_key=f"issue:{issue.pk}:publish-mail"
        )
    return issue
