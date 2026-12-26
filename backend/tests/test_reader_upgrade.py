from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from unittest.mock import patch

import pytest
from accounts.models import CaptchaChallenge, RateBucket, User
from accounts.protection import consume, digest
from core.models import Delivery, Issue, Run, Subscription
from core.services.issues import publish_issue
from core.services.mail import deliver_issue
from core.services.presentation import index_issue
from django.core import mail
from django.db import close_old_connections
from django.utils import timezone
from rest_framework.test import APIClient

pytestmark = [pytest.mark.django_db, pytest.mark.real_guard]


def captcha(client, purpose="register"):
    with patch("accounts.protection.secrets.choice", return_value="A"):
        result = client.get("/api/v1/auth/captcha/", {"purpose": purpose})
    assert result.status_code == 200, result.data
    assert result.data["image"].startswith("data:image/png;base64,")
    assert set(result.data) == {"challenge_id", "image", "expires_in"}
    return {"challenge_id": result.data["challenge_id"], "captcha_answer": "AAAAA"}


def test_real_guard_registration_and_single_use():
    c = APIClient()
    payload = {"email": "new@qq.com", "password": "NewReader-8x39!"}
    assert c.post("/api/v1/auth/register/", payload).status_code == 400
    challenge = captcha(c)
    r = c.post("/api/v1/auth/register/", {**payload, **challenge})
    assert r.status_code == 202
    assert not User.objects.get(email=payload["email"]).email_verified
    assert len(mail.outbox) == 1
    assert c.post("/api/v1/auth/register/", {**payload, **challenge}).status_code == 400


def test_captcha_wrong_expired_cross_session_and_purpose():
    c = APIClient()
    ch = captcha(c)
    payload = {"email": "reader@qq.com", "password": "NewReader-8x39!"}
    assert APIClient().post("/api/v1/auth/register/", {**payload, **ch}).status_code == 400
    assert c.post("/api/v1/auth/resend/", {**payload, **ch}).status_code == 400
    ch["captcha_answer"] = "WRONG"
    assert c.post("/api/v1/auth/register/", {**payload, **ch}).status_code == 400
    ch["captcha_answer"] = "AAAAA"
    assert c.post("/api/v1/auth/register/", {**payload, **ch}).status_code == 400
    ch = captcha(c)
    CaptchaChallenge.objects.filter(pk=ch["challenge_id"]).update(
        expires_at=timezone.now() - timedelta(seconds=1)
    )
    assert c.post("/api/v1/auth/register/", {**payload, **ch}).status_code == 400


def test_email_cooldown_is_shared_and_survives_cache_clear(user):
    from django.core.cache import cache

    c = APIClient()
    assert (
        c.post(
            "/api/v1/auth/password-reset/", {"email": user.email, **captcha(c, "password-reset")}
        ).status_code
        == 202
    )
    cache.clear()
    r = c.post("/api/v1/auth/resend/", {"email": user.email, **captcha(c, "resend")})
    assert r.status_code == 429 and 1 <= int(r["Retry-After"]) <= 60
    RateBucket.objects.filter(key=digest(f"mail-address-minute:{user.email}")).update(
        expires_at=timezone.now() - timedelta(seconds=1)
    )
    assert (
        c.post("/api/v1/auth/resend/", {"email": user.email, **captcha(c, "resend")}).status_code
        == 202
    )


def test_login_challenge_after_three_failures_and_success(user):
    c = APIClient()
    payload = {"email": user.email, "password": "wrong"}
    for _ in range(3):
        result = c.post("/api/v1/auth/login/", payload)
        assert result.status_code == 400
    assert result.data["error"]["code"] == "captcha_required"
    assert (
        c.post("/api/v1/auth/login/", {**payload, "password": "validPass-2843!"}).status_code == 400
    )
    assert (
        c.post(
            "/api/v1/auth/login/", {**payload, "password": "validPass-2843!", **captcha(c, "login")}
        ).status_code
        == 200
    )


def test_duplicate_registration_does_not_change_password():
    c = APIClient()
    payload = {"email": "again@qq.com", "password": "OriginalPass-827!"}
    assert c.post("/api/v1/auth/register/", {**payload, **captcha(c)}).status_code == 202
    RateBucket.objects.all().delete()
    assert (
        c.post(
            "/api/v1/auth/register/", {**payload, "password": "OtherPass-92!", **captcha(c)}
        ).status_code
        == 202
    )
    assert User.objects.get(email=payload["email"]).check_password(payload["password"])
    assert len(mail.outbox) == 2


@pytest.mark.django_db(transaction=True)
def test_limits_reserve_atomically_across_connections():
    def attempt(_):
        close_old_connections()
        try:
            consume([("concurrent-unit", 3, 60)])
            return True
        except Exception as exc:
            from rest_framework.exceptions import Throttled

            if not isinstance(exc, Throttled):
                raise
            return False
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(attempt, range(6)))
    assert sum(results) == 3


def draft(analysis):
    from core.services.issues import generate_issue

    run = Run.objects.create(kind="generate", topic=analysis.topic)
    return Issue.objects.get(pk=generate_issue(run)["issue_id"])


def test_publish_captures_recipients_and_late_subscriptions_are_not_sent(analysis, user):
    issue = draft(analysis)
    Subscription.objects.create(user=user, topic=issue.topic)
    publish_issue(issue.pk)
    assert Delivery.objects.filter(issue=issue, user=user).count() == 1
    assert Run.objects.filter(schedule_key=f"issue:{issue.pk}:publish-mail").count() == 1
    publish_issue(issue.pk)
    assert Delivery.objects.count() == 1
    later = User.objects.create_user("late@example.test", "ValidPass-782!", email_verified=True)
    Subscription.objects.create(user=later, topic=issue.topic)
    assert deliver_issue(issue.pk)["simulated"] == 1
    assert not Delivery.objects.filter(user=later).exists()
    assert deliver_issue(issue.pk)["simulated"] == 0


def test_publish_rolls_back_if_queue_fails(analysis, user):
    issue = draft(analysis)
    Subscription.objects.create(user=user, topic=issue.topic)
    with patch("core.services.jobs.enqueue", side_effect=RuntimeError("queue down")):
        with pytest.raises(RuntimeError):
            publish_issue(issue.pk)
    issue.refresh_from_db()
    assert issue.status == "draft" and not Delivery.objects.filter(issue=issue).exists()


def test_unsubscribe_before_worker_sends(analysis, user):
    issue = draft(analysis)
    sub = Subscription.objects.create(user=user, topic=issue.topic)
    publish_issue(issue.pk)
    sub.active = False
    sub.save()
    assert deliver_issue(issue.pk)["skipped"] == 1
    assert not mail.outbox


def test_search_labels_and_ownership_use_reviewed_body(issue, member):
    user = member
    item = issue.items.get()
    issue.body = "1. 人工审核的数学标题\n速读：这是审核后的重点。\n补充重要细节。\n原文：https://example.org/proof"
    issue.save()
    index_issue(issue)
    c = APIClient()
    c.force_login(user)
    result = c.post("/api/v1/me/favorites/", {"item": item.pk})
    assert result.status_code == 201 and result.data["favorite_count"] == 1
    assert c.post("/api/v1/me/favorites/", {"item": item.pk}).data["favorite_count"] == 1
    for query in ["?q=审核", "?field=math", "?q=细节&field=math"]:
        data = c.get("/api/v1/me/favorites/" + query).json()
        assert data["count"] == 1, data
        assert data["results"][0]["reading"]["title"] == "人工审核的数学标题"
    assert c.get("/api/v1/me/favorites/?q=不存在").json()["count"] == 0
    assert c.get("/api/v1/me/favorites/?field=unknown").status_code == 400
    assert APIClient().get("/api/v1/me/favorites/").status_code == 403
    other = User.objects.create_user("another@example.test", "ValidPass-829!", email_verified=True)
    other.member_until = member.member_until
    other.save(update_fields=["member_until"])
    c.force_login(other)
    assert c.get("/api/v1/me/favorites/").json()["count"] == 0
    assert c.delete("/api/v1/me/favorites/" + str(result.data["id"]) + "/").status_code == 404


def assessment():
    keys = ["impact", "progress", "evidence", "relevance", "timeliness"]
    return {
        "scores": {k: 4 for k in keys},
        "reasons": {k: "具体来源支持的事实，限定条件已核对。" for k in keys},
        "event_key": "test-event",
        "reason": "值得关注的具体进展。",
        "excluded": False,
    }


def test_featured_review_publish_and_permissions(issue, admin, user):
    c = APIClient()
    c.force_login(admin)
    item = issue.items.get()
    response = c.post(f"/api/v1/admin/featured/{item.pk}/assess/", assessment(), format="json")
    assert response.status_code == 200, response.data
    week = timezone.localtime(issue.period_start).date().isoformat()
    result = c.post("/api/v1/admin/featured/prepare/", {"week_start": week})
    assert result.status_code == 200, result.data
    assert len(result.data["entries"]) == 1
    assert APIClient().get("/api/v1/featured/").data["edition"] is None
    pk = result.data["id"]
    assert c.post(f"/api/v1/admin/featured/{pk}/publish/").status_code == 200
    public = APIClient().get("/api/v1/featured/").data["edition"]
    assert len(public["entries"]) == 1 and "assessment" not in public["entries"][0]
    c.force_login(user)
    assert c.get("/api/v1/admin/featured/").status_code == 403


def test_featured_insufficient_evidence_or_changed_review_is_blocked(issue, admin):
    c = APIClient()
    c.force_login(admin)
    item = issue.items.get()
    value = assessment()
    value["scores"]["evidence"] = 2
    assert (
        c.post(f"/api/v1/admin/featured/{item.pk}/assess/", value, format="json").status_code == 200
    )
    week = timezone.localtime(issue.period_start).date().isoformat()
    result = c.post("/api/v1/admin/featured/prepare/", {"week_start": week})
    assert result.data["entries"] == []
    assert c.post(f"/api/v1/admin/featured/{result.data['id']}/publish/").status_code == 400
    c.post(f"/api/v1/admin/featured/{item.pk}/assess/", assessment(), format="json")
    result = c.post("/api/v1/admin/featured/prepare/", {"week_start": week})
    value = assessment()
    value["excluded"] = True
    value["exclusion_reason"] = "需要进一步核查"
    c.post(f"/api/v1/admin/featured/{item.pk}/assess/", value, format="json")
    assert c.post(f"/api/v1/admin/featured/{result.data['id']}/publish/").status_code == 400


def test_featured_deduplicates_events_and_caps_five(issue, admin):
    import hashlib

    from core.models import Analysis, Article, IssueItem, ItemAssessment
    from core.services.featured import select_items
    from core.services.issues import render_issue_body

    base = issue.items.get()
    for number in range(2, 8):
        url = f"https://example.org/unique-{number}"
        article = Article.objects.create(
            url=url,
            url_hash=hashlib.sha256(url.encode()).hexdigest(),
            title=f"研究进展{number}",
            content="已有原始材料。",
            content_hash=str(number),
            content_state="full",
            effective_at=base.article.effective_at,
        )
        analysis = Analysis.objects.create(
            article=article,
            topic=issue.topic,
            run=base.analysis.run,
            model="test",
            prompt_version="test",
            topic_version=1,
            fingerprint=str(number),
            status="succeeded",
        )
        IssueItem.objects.create(
            issue=issue,
            article=article,
            analysis=analysis,
            position=number,
            snapshot={
                "title": article.title,
                "summary": "有具体条件的补充细节。",
                "quick_summary": "一项本期新进展。",
                "url": url,
                "sources": [],
                "relevance": "属于本期主题。",
                "content_state": "full",
            },
        )
    issue.body = render_issue_body(x.snapshot for x in issue.items.all())
    issue.save()
    index_issue(issue)
    rows = list(issue.items.select_related("reading", "article"))
    for i, item in enumerate(rows):
        a = assessment()
        ItemAssessment.objects.create(
            item=item,
            scores=a["scores"],
            reasons=a["reasons"],
            total=80,
            event_key="same-event" if i < 2 else f"event-{i}",
            reason=a["reason"],
            reviewed_digest=item.reading.digest,
            reviewed_by=admin,
        )
    picked = select_items(rows)
    assert len(picked) == 5
    assert len({a.event_key for _, a in picked}) == 5


def test_favorite_total_counts_distinct_readers(issue, member):
    user = member
    from core.models import Favorite

    item = issue.items.get()
    other = User.objects.create_user("second@example.test", "SecondPass-938!", email_verified=True)
    Favorite.objects.create(item=item, user=other)
    c = APIClient()
    c.force_login(user)
    created = c.post("/api/v1/me/favorites/", {"item": item.pk})
    assert created.data["favorite_count"] == 2
    assert c.get(f"/api/v1/issues/{issue.pk}/").data["items"][0]["favorite_count"] == 2
    c.delete(f"/api/v1/me/favorites/{created.data['id']}/")
    assert c.get(f"/api/v1/issues/{issue.pk}/").data["items"][0]["favorite_count"] == 1
