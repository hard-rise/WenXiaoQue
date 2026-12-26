import pytest
from django.core.cache import cache


@pytest.fixture(autouse=True)
def isolated_external_services(settings):
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    settings.AI_ENABLED = False
    settings.SCHEDULER_ENABLED = False
    settings.CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
    settings.REST_FRAMEWORK = {
        **settings.REST_FRAMEWORK,
        "DEFAULT_THROTTLE_RATES": {
            "anon": "10000/hour",
            "user": "10000/hour",
            "auth": "10000/hour",
            "login": "10000/hour",
        },
    }
    cache.clear()


@pytest.fixture
def user(db):
    from accounts.models import User

    return User.objects.create_user("reader@example.test", "validPass-2843!", email_verified=True)


@pytest.fixture
def admin(db):
    from accounts.models import User

    return User.objects.create_superuser("admin@example.test", "validPass-2843!")


@pytest.fixture
def topic(db):
    from core.models import Topic

    return Topic.objects.create(
        slug="ai-math",
        name="AI 与数学",
        config={"keyword_groups": [["llm", "人工智能"], ["proof", "数学"]]},
    )


@pytest.fixture
def source(db, topic):
    from core.models import Source

    s = Source.objects.create(name="Sample", url="https://example.org/feed", extract_full=False)
    s.topics.add(topic)
    return s


@pytest.fixture
def article(source):
    from datetime import timedelta

    from core.services.collection import upsert_article
    from core.services.issues import previous_week

    return upsert_article(
        source,
        {
            "url": "https://example.org/proof",
            "title": "LLM formal proof",
            "content": "An LLM assists mathematical proof. " * 25,
            "content_state": "summary",
            "published_at": previous_week()[0] + timedelta(days=1),
        },
    )[0]


@pytest.fixture
def analysis(article, topic):
    from core.models import Analysis, Run
    from core.services.ai import fingerprint
    from core.services.horizon import PROMPT_VERSION
    from django.conf import settings

    run = Run.objects.create(kind="analyze", status="succeeded")
    key = fingerprint(article, topic)
    return Analysis.objects.create(
        article=article,
        topic=topic,
        run=run,
        status="succeeded",
        fingerprint=key,
        cache_key=key,
        model=settings.AI_MODEL,
        prompt_version=PROMPT_VERSION,
        topic_version=topic.version,
        score=8,
        summary="这是测试摘要，不代表真实研究结果。",
        reason="测试主题关联",
    )


@pytest.fixture
def issue(analysis):
    from core.models import Run
    from core.services.issues import generate_issue, publish_issue

    run = Run.objects.create(kind="generate", topic=analysis.topic)
    result = generate_issue(run)
    return publish_issue(result["issue_id"])


@pytest.fixture(autouse=True)
def auth_form_test_helper(request, settings, monkeypatch):
    if request.node.get_closest_marker("real_guard"):
        return
    from datetime import timedelta

    from accounts.models import CaptchaChallenge, RateBucket
    from accounts.protection import digest
    from django.utils import timezone
    from rest_framework.test import APIClient

    original = APIClient.post

    def post(self, path, data=None, **kwargs):
        purposes = {
            "/api/v1/auth/register/": "register",
            "/api/v1/auth/resend/": "resend",
            "/api/v1/auth/password-reset/": "password-reset",
            "/api/v1/auth/login/": "login",
        }
        if path in purposes and isinstance(data, dict):
            payload = dict(data)
            challenge = CaptchaChallenge.objects.create(
                session_digest=digest(self.session.session_key),
                purpose=purposes[path],
                answer_digest=digest("TEST5"),
                expires_at=timezone.now() + timedelta(minutes=5),
            )
            payload.update(challenge_id=str(challenge.pk), captcha_answer="TEST5")
            data = payload
            # Older functional tests concentrate on eligibility/mail errors, not rate limits.
            RateBucket.objects.filter(
                key__in=[
                    digest(f"mail-address-minute:{data.get('email', '').strip().lower()}"),
                    digest(f"mail-address-hour:{data.get('email', '').strip().lower()}"),
                    digest(f"mail-address-day:{data.get('email', '').strip().lower()}"),
                ]
            ).delete()
        return original(self, path, data, **kwargs)

    monkeypatch.setattr(APIClient, "post", post)


@pytest.fixture
def member(user):
    from datetime import timedelta

    from django.utils import timezone

    user.member_until = timezone.now() + timedelta(days=2)
    user.save(update_fields=["member_until"])
    return user
