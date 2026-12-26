from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from core.services.periods import issue_period, run_period
from rest_framework.test import APIClient


def test_current_week_requires_opt_in_and_does_not_allow_future():
    now = datetime(2026, 11, 29, 10, tzinfo=timezone.utc)
    with pytest.raises(ValueError):
        issue_period("2026-11-23", now)
    start, end = issue_period("2026-11-23", now, allow_current=True)
    assert start.isoformat() == "2026-11-23T00:00:00+08:00"
    assert end.isoformat() == "2026-11-30T00:00:00+08:00"
    with pytest.raises(ValueError):
        issue_period("2026-11-30", now, allow_current=True)
    run = SimpleNamespace(params={"week_start":"2026-11-23", "allow_current_week":True}, created_at=now)
    with patch("django.utils.timezone.now", return_value=now+timedelta(days=2)):
        assert run_period(run) == (start, end, now)


@pytest.mark.django_db
def test_only_admin_can_queue_current_week_and_generation_observes_cutoff(admin, user, analysis):
    from core.models import Issue, Run
    from core.services.issues import generate_issue
    now = datetime(2026, 11, 29, 10, tzinfo=timezone.utc)
    client = APIClient()
    payload = {"kind":"generate", "topic":analysis.topic_id, "week_start":"2026-11-23", "allow_current_week":True}
    client.force_authenticate(user)
    assert client.post('/api/v1/admin/runs/', payload).status_code == 403
    client.force_authenticate(admin)
    with patch('django.utils.timezone.now', return_value=now):
        response=client.post('/api/v1/admin/runs/', payload)
        assert response.status_code == 202
    run=Run.objects.get(pk=response.data['id'])
    article=analysis.article
    article.effective_at=now+timedelta(hours=1)
    article.save()
    assert generate_issue(run)['items'] == 0
    article.effective_at=now-timedelta(hours=1)
    article.save()
    run.params['replace_draft']=True
    run.save()
    result=generate_issue(run)
    issue=Issue.objects.get(pk=result['issue_id'])
    assert result['items'] == 1
    assert issue.coverage['cutoff_at'] == now.isoformat()
    assert '截稿' in issue.body
