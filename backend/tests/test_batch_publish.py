import pytest
from core.models import Delivery, Issue, Run, Subscription, Topic
from core.services.issues import generate_issue
from rest_framework.test import APIClient

PATH = "/api/v1/admin/issues/batch-publish/"


@pytest.fixture
def batch(analysis, admin, user, source):
    client = APIClient()
    client.force_authenticate(admin)
    ids = []
    for n in range(2):
        if n:
            analysis.pk = None
            analysis.topic = Topic.objects.create(
                name="Another", slug="another", config=analysis.topic.config
            )
            from core.services.ai import fingerprint

            source.topics.add(analysis.topic)
            analysis.fingerprint = fingerprint(analysis.article, analysis.topic)
            analysis.cache_key = "another"
            analysis.save()
        run = Run.objects.create(kind="generate", topic=analysis.topic)
        ids.append(generate_issue(run)["issue_id"])
        Subscription.objects.create(user=user, topic=analysis.topic)
    return client, ids


def test_send(batch, user):
    client, ids = batch
    preview = client.post(PATH, dict(ids=ids), format="json").json()
    assert preview["readers"] == 1 and preview["emails"] == 2
    assert not Delivery.objects.exists()
    data = dict(ids=ids, revision=preview["revision"])
    assert client.post(PATH, data, format="json").status_code == 200
    assert client.post(PATH, data, format="json").status_code == 400
    assert Delivery.objects.count() == Run.objects.filter(kind="deliver").count() == 2
    client.force_authenticate(user)
    assert client.post(PATH, data, format="json").status_code == 403


@pytest.mark.parametrize("change", ["body", "unsubscribe", "broken"])
def test_invalidated(batch, change):
    client, ids = batch
    if change == "broken":
        Issue.objects.get(pk=ids[-1]).items.update(snapshot={})
    preview = client.post(PATH, dict(ids=ids), format="json").json()
    if change == "body":
        Issue.objects.filter(pk=ids[-1]).update(body="changed")
    if change == "unsubscribe":
        Subscription.objects.update(active=False)
    assert (
        client.post(PATH, dict(ids=ids, revision=preview["revision"]), format="json").status_code
        == 400
    )
    assert not Delivery.objects.exists()
    assert not Run.objects.filter(kind="deliver").exists()
    assert Issue.objects.filter(status="draft").count() == 2


def test_select_one_without_mail(batch, user):
    client, ids = batch
    user.mail_enabled = False
    user.save()
    data = {"ids": ids[:1]}
    preview = client.post(PATH, data, format="json").json()
    assert preview["emails"] == 0
    data["revision"] = preview["revision"]
    assert client.post(PATH, data, format="json").status_code == 200
    assert not Delivery.objects.exists()
    assert Issue.objects.get(pk=ids[1]).status == "draft"


def test_invalid_selection(batch):
    from datetime import timedelta

    client, ids = batch
    issue = Issue.objects.get(pk=ids[0])
    issue.period_start -= timedelta(days=7)
    issue.period_end -= timedelta(days=7)
    issue.save()
    for selection in [[], ids, [ids[0], ids[0]]]:
        assert client.post(PATH, {"ids": selection}, format="json").status_code == 400
