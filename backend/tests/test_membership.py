from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from core.membership import next_month
from core.models import Issue, MembershipRequest
from core.services.importance import DIMENSIONS
from django.utils import timezone
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db
mine = "/api/v1/me/membership/"
queue = "/api/v1/admin/memberships/"
rank = "/api/v1/ranking/"
fav = "/api/v1/me/favorites/"


def client(user):
    c = APIClient()
    c.force_login(user)
    return c


def test_apply_and_renew(user, admin):
    reader, editor = client(user), client(admin)
    assert APIClient().post(mine).status_code == 403
    assert reader.get(queue).status_code == 403
    patched = reader.patch("/api/v1/auth/me/", {"member_until": "2099-01-01", "is_member": True}, format="json")
    assert not patched.data["is_member"] and patched.data["member_until"] is None
    for _ in range(2):
        assert reader.post(mine, {"is_member": True, "plan": "all"}).data["status"] == "pending"
    assert not reader.get("/api/v1/auth/me/").data["is_member"]
    row = MembershipRequest.objects.get()
    assert editor.get(queue).data[0]["id"] == row.pk
    url = f"{queue}{row.pk}/"
    assert reader.post(url, {"action": "approve"}).status_code == 403
    assert editor.post(url, {"action": "approve"}).data["is_member"]
    assert editor.post(url, {"action": "approve"}).status_code == 409
    user.refresh_from_db()
    end = user.member_until
    for action in ["reject", "approve"]:
        reader.post(mine, {"plan":"all"})
        pk = MembershipRequest.objects.get(status="pending").pk
        assert editor.post(f"{queue}{pk}/", {"action": action}).status_code == 200
        user.refresh_from_db()
        assert user.member_until == (end if action == "reject" else next_month(end))
    assert not editor.get(queue).data


def test_expiry_and_free_access(issue, member):
    c = client(member)
    item = issue.items.get()
    saved = c.post(fav, {"item": item.pk}).data["id"]
    new = Issue.objects.create(topic=issue.topic, period_start=issue.period_start+timedelta(days=7),
        period_end=issue.period_end+timedelta(days=7), status="published", title="latest")
    path = f"/api/v1/issues/{issue.pk}/"
    assert c.get(path).status_code == 200
    assert len(c.get("/api/v1/issues/editions/").data) == 2
    member.member_until = timezone.now()
    member.save()
    for reader in [c, APIClient()]:
        assert reader.get(path).status_code == 404
        assert reader.get(f"/api/v1/issues/{new.pk}/").status_code == 200
        assert reader.get("/api/v1/issues/").data["count"] == 1
        assert [x["id"] for x in reader.get("/api/v1/issues/editions/").data] == [new.pk]
        for url in [rank, fav, fav+"facets/"]:
            assert reader.get(url).status_code == 403
        assert reader.post(fav, {"item": item.pk}).status_code == 403
        assert reader.delete(f"{fav}{saved}/").status_code == 403
    assert c.post("/api/v1/me/subscriptions/", {"topic": issue.topic_id}).status_code == 201
    member.member_until = timezone.now()+timedelta(days=1)
    member.save()
    assert c.get(fav).data["count"] == 1


def test_week_rank(issue, member):
    c = client(member)
    item = issue.items.get()
    item.analysis.importance = {"scores": dict.fromkeys(DIMENSIONS, 4), "reasons": dict.fromkeys(DIMENSIONS, "依据")}
    item.analysis.save()
    result = c.get(rank+"?issue="+str(issue.pk))
    assert "no-store" in result["Cache-Control"]
    assert [(r["id"],r["score"]) for r in result.data] == [(item.pk,80)]
    assert c.get(rank+"?issue=abc").status_code == 400
    item.analysis.importance["scores"]["evidence"] = 2
    item.analysis.save()
    assert c.get(rank).data == []


def test_end_of_month():
    start = datetime(2028, 1, 31, 8, tzinfo=ZoneInfo("Asia/Shanghai"))
    assert next_month(start) == start.replace(month=2,day=29)
    assert next_month(start.replace(month=12)).year == 2029


def test_single_scope_across_past_current_ranking_and_favorites(user, admin, issue):
    from core.models import Favorite, Topic
    reader, editor = client(user), client(admin)
    item = issue.items.get()
    item.analysis.importance = {"scores": dict.fromkeys(DIMENSIONS, 4), "reasons": dict.fromkeys(DIMENSIONS, "依据")}
    item.analysis.save()
    allowed = Topic.objects.create(slug="other", name="其他栏目")
    other = Issue.objects.create(topic=allowed, period_start=issue.period_start,
        period_end=issue.period_end, status="published", title="other")
    for body in [{"plan":"single"}, {"plan":"single","topic":[allowed.pk,issue.topic_id]},
                 {"plan":"all","topic":allowed.pk}, {"plan":"free"}, {"plan":"single","topic":999999}]:
        assert reader.post(mine,body,format="json").status_code == 400
    selected={"plan":"single","topic":allowed.pk}
    assert reader.post(mine,selected).data["pending_topic"]==allowed.pk
    assert reader.post(mine,{"plan":"all"}).status_code==409
    row=editor.get(queue).data[0]
    assert row["topic"]==allowed.name
    assert editor.post(queue+str(row["id"])+"/",{"action":"approve","topic":issue.topic_id}).data["member_topic_id"]==allowed.pk
    assert reader.get("/api/v1/auth/me/").data["member_plan"]=="single"
    assert reader.post(mine,{"plan":"all"}).status_code==400
    assert reader.post(mine,{"plan":"single","topic":issue.topic_id}).status_code==400
    assert reader.post("/api/v1/me/subscriptions/",{"topic":issue.topic_id}).status_code==201
    assert reader.get(f"/api/v1/issues/{issue.pk}/").status_code==200
    assert reader.get(rank+f"?issue={issue.pk}").status_code==404
    assert reader.get(rank+f"?issue={other.pk}").data==[]
    assert reader.post(fav,{"item":item.pk}).status_code==403
    saved=Favorite.objects.create(item=item,user=user)
    assert reader.get(fav).data["count"]==0
    assert reader.get(fav+"facets/").data=={"counts":{}}
    assert reader.delete(fav+str(saved.pk)+"/").status_code==404
    for topic in [issue.topic, allowed]:
        Issue.objects.create(topic=topic,period_start=issue.period_start+timedelta(days=7),
              period_end=issue.period_end+timedelta(days=7),status="published",title="next")
    assert reader.get(f"/api/v1/issues/{issue.pk}/").status_code==404
    assert reader.get(f"/api/v1/issues/{other.pk}/").status_code==200
    assert reader.get("/api/v1/issues/?archive=1").data["count"]==2
    assert len(reader.get("/api/v1/issues/editions/").data)==3
    user.refresh_from_db()
    user.member_until=timezone.now()
    user.save(update_fields=["member_until"])
    assert reader.get(f"/api/v1/issues/{other.pk}/").status_code==404
    assert reader.post(mine,{"plan":"single","topic":issue.topic_id}).status_code==200
    row=editor.get(queue).data[0]
    editor.post(queue+str(row["id"])+"/",{"action":"approve"})
    assert reader.get(fav).data["count"]==1
    assert reader.post(fav,{"item":item.pk}).status_code==201
    assert reader.get(rank+f"?issue={issue.pk}").data[0]["score"]==80
    assert reader.get(f"/api/v1/issues/{other.pk}/").status_code==404
