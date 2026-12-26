from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from unittest.mock import patch

import pytest
from accounts.protection import digest
from core.models import IssueItem, ItemViewReceipt
from core.services.engagement import prune_view_receipts, record_view
from django.db import close_old_connections
from django.db.models.query import QuerySet
from rest_framework.test import APIClient

pytestmark = [pytest.mark.django_db, pytest.mark.real_guard]


def prepared(client):
    assert client.get("/api/v1/reading-session/").status_code == 200
    return client


def test_repeat_read_get_and_public_counts(issue, member):
    user = member
    item = issue.items.get()
    c = prepared(APIClient())
    assert c.get(f"/api/v1/issues/{issue.pk}/").status_code == 200
    item.refresh_from_db()
    assert item.view_count == 0
    path = f"/api/v1/items/{item.pk}/view/"
    assert c.post(path).data == {"view_count": 1, "counted": True}
    assert c.post(path).data == {"view_count": 1, "counted": False}
    # Login in the same browser does not count again; a second browser for this
    # account also deduplicates by the user receipt created on login.
    c.force_authenticate(user=user)
    assert c.post(path).data["counted"] is False
    other = prepared(APIClient())
    other.force_authenticate(user=user)
    assert other.post(path).data["view_count"] == 1
    response = c.get(f"/api/v1/issues/{issue.pk}/")
    assert response.data["items"][0]["view_count"] == 1
    favorite = c.post("/api/v1/me/favorites/", {"item": item.pk})
    assert favorite.data["view_count"] == 1
    assert c.get("/api/v1/me/favorites/").data["results"][0]["view_count"] == 1


def test_draft_admin_cookie_and_csrf_guards(issue, admin):
    item = issue.items.get()
    path = f"/api/v1/items/{item.pk}/view/"
    c = APIClient(enforce_csrf_checks=True)
    prepared(c)
    assert c.post(path).status_code == 403
    token = c.get("/api/v1/auth/csrf/").data["csrfToken"]
    assert c.post(path, HTTP_X_CSRFTOKEN=token).status_code == 200
    c.cookies["wqx_reader"] = "forged"
    assert c.post(path, HTTP_X_CSRFTOKEN=token).status_code == 400
    c = prepared(APIClient())
    c.force_authenticate(user=admin)
    assert c.post(path).data == {"view_count": 1, "counted": False}
    issue.status = "draft"
    issue.save(update_fields=["status"])
    assert c.post(path).status_code == 404
    assert c.post("/api/v1/items/999999/view/").status_code == 404
    assert c.get(path).status_code == 405


def test_bj_day_rollover_and_receipt_retention(issue):
    item = issue.items.get()
    today = date(2026, 11, 23)
    assert record_view(item.pk, [digest("first")], today - timedelta(days=2))["counted"]
    assert record_view(item.pk, [digest("first")], today)["counted"]
    with patch("core.services.engagement.view_day", return_value=today):
        assert prune_view_receipts() == 1
    item.refresh_from_db()
    assert item.view_count == 2
    assert ItemViewReceipt.objects.count() == 1
    assert not record_view(item.pk, [digest("first")], today)["counted"]


def test_counter_failure_rolls_back_receipt(issue):
    item = issue.items.get()
    original = QuerySet.update

    def fail(self, **kwargs):
        if self.model is IssueItem and "view_count" in kwargs:
            raise RuntimeError("simulated database write failure")
        return original(self, **kwargs)

    with patch.object(QuerySet, "update", fail), pytest.raises(RuntimeError):
        record_view(item.pk, [digest("rollback")])
    item.refresh_from_db()
    assert item.view_count == 0 and not ItemViewReceipt.objects.exists()


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("identity,expected", [("same", 1), ("different", 8), ("shared-user", 1)])
def test_concurrent_views_never_double_count_or_lose_updates(issue, identity, expected):
    item = issue.items.get()
    pk = item.pk

    def run(index):
        close_old_connections()
        try:
            keys = [digest("same" if identity == "same" else f"browser-{index}")]
            if identity == "shared-user":
                keys.append(digest("one-account"))
            return record_view(pk, keys)["counted"]
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(run, range(8)))
    item.refresh_from_db()
    assert sum(results) == expected
    assert item.view_count == expected


def test_view_rate_limit_is_database_backed(issue):
    from accounts.models import RateBucket
    from django.utils import timezone

    item = issue.items.get()
    c = prepared(APIClient())
    RateBucket.objects.create(
        key=digest("record-view:ip:127.0.0.1"),
        count=120,
        expires_at=timezone.now() + timedelta(minutes=1),
    )
    assert c.post(f"/api/v1/items/{item.pk}/view/").status_code == 429
    item.refresh_from_db()
    assert item.view_count == 0
