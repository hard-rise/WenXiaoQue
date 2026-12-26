"""Daily deduplicated views. Each count and its receipts commit together."""

from datetime import timedelta

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from core.models import IssueItem, ItemViewReceipt

from .periods import BEIJING


def view_day():
    return timezone.localdate(timezone.now(), BEIJING)


def record_view(item_id, viewer_digests, day=None):
    day = day or view_day()
    keys = sorted(set(viewer_digests))
    if not keys:
        raise ValueError("A server-generated viewer identity is required.")
    with transaction.atomic():
        # Lock the counter first: duplicate checks and distinct visitors serialize
        # on the same item. The UNIQUE receipt is a second database-level guard.
        item = IssueItem.objects.select_for_update().get(pk=item_id, issue__status="published")
        counted = not ItemViewReceipt.objects.filter(
            item=item, day=day, viewer_digest__in=keys
        ).exists()
        ItemViewReceipt.objects.bulk_create(
            [ItemViewReceipt(item=item, day=day, viewer_digest=key) for key in keys],
            ignore_conflicts=True,
        )
        if counted:
            IssueItem.objects.filter(pk=item.pk).update(view_count=F("view_count") + 1)
            item.refresh_from_db(fields=["view_count"])
        return {"view_count": item.view_count, "counted": counted}


def prune_view_receipts():
    # Keep today and yesterday only; deleting receipts never resets the counter.
    return ItemViewReceipt.objects.filter(day__lt=view_day() - timedelta(days=1)).delete()[0]
