import json

from accounts.mail_policy import outbound_recipient_error
from django.conf import settings
from django.db import transaction
from django.utils.crypto import constant_time_compare, salted_hmac
from rest_framework import serializers

from core.models import Issue

from .issues import issue_revision, publish_issue, recipients


class BatchInput(serializers.Serializer):
    ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1, max_value=2**63 - 1),
        min_length=1,
        max_length=30,
    )
    revision = serializers.CharField(required=False, max_length=64)


@transaction.atomic
def prepare_batch(ids, revision=None):
    query = Issue.objects.filter(pk__in=ids).order_by("pk")
    if revision is not None:
        query = query.select_for_update()
    issues = list(query)
    if (
        not issues
        or len(issues) != len(ids)
        or len({(i.period_start, i.period_end) for i in issues}) != 1
    ):
        raise ValueError("请重新选择同一周的草稿。")
    state = [settings.EMAIL_BACKEND]
    rows, readers, targets = [], set(), {}
    for issue in issues:
        if issue.status != "draft" or not issue.body.strip() or not issue.items.exists():
            raise ValueError("刊物状态已改变或内容为空，请刷新后查看。")
        addresses = [
            (pk, email)
            for pk, email in recipients(issue)
            .order_by("user_id")
            .values_list("user_id", "user__email")
            if not outbound_recipient_error(email)
        ]
        draft_revision = issue_revision(issue)
        state.append(
            [
                issue.pk,
                issue.topic_id,
                issue.period_start.isoformat(),
                issue.period_end.isoformat(),
                draft_revision,
                addresses,
            ]
        )
        targets[issue.pk] = [pk for pk, _ in addresses]
        readers.update(targets[issue.pk])
        rows.append(dict(id=issue.pk, title=issue.title, body=issue.body, count=len(addresses), draft_revision=draft_revision))
    token = salted_hmac("weekly-batch-v1", json.dumps(state), algorithm="sha256").hexdigest()
    if revision is not None:
        if not constant_time_compare(token, revision):
            raise ValueError("草稿或收件名单有变化，请刷新后再次核对。")
        for issue in issues:
            publish_issue(issue.pk, recipient_ids=targets[issue.pk])
    return dict(
        revision=token,
        published=revision is not None,
        rows=rows,
        readers=len(readers),
        emails=sum(len(t) for t in targets.values()),
        smtp="smtp" in settings.EMAIL_BACKEND,
    )
