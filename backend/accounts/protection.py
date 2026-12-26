"""Database-backed, cross-process limits and single-use local image challenges."""

import base64
import hashlib
import hmac
import io
import math
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import Throttled, ValidationError
from rest_framework.throttling import BaseThrottle

from .models import CaptchaChallenge, RateBucket

ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"


def digest(value):
    return hmac.new(settings.SECRET_KEY.encode(), str(value).encode(), hashlib.sha256).hexdigest()


def client_ip(request):
    # Proxy headers are used only when the deployment declares one trusted proxy.
    if not settings.DEBUG:
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
        if forwarded:
            return forwarded.split(",")[-1].strip()
    return request.META.get("REMOTE_ADDR", "unknown")


def consume(rules):
    """Check and reserve all limits atomically, serializing each key in fixed order."""
    now = timezone.now()
    waits = []
    prepared = [(digest(key), limit, seconds) for key, limit, seconds in rules]
    # Bootstrap in autocommit before acquiring write locks. A get_or_create inside
    # the reservation transaction can deadlock when simultaneous inserts collide.
    for key, _, seconds in prepared:
        RateBucket.objects.get_or_create(
            key=key, defaults={"expires_at": now + timedelta(seconds=seconds)}
        )
    with transaction.atomic():
        rows = []
        for key, limit, seconds in sorted(prepared):
            row = RateBucket.objects.select_for_update().get(key=key)
            if row.expires_at <= now:
                row.count = 0
                row.expires_at = now + timedelta(seconds=seconds)
            if row.count >= limit:
                waits.append(max(1, math.ceil((row.expires_at - now).total_seconds())))
            rows.append(row)
        if waits:
            raise Throttled(wait=max(waits), detail="操作过于频繁，请按倒计时稍后重试。")
        for row in rows:
            row.count += 1
            row.save()


def limit(request, scope, limit_value, seconds):
    consume([(f"{scope}:ip:{client_ip(request)}", limit_value, seconds)])


def mail_limits(request, email):
    cfg = settings.AUTH_GUARD_LIMITS
    consume(
        [
            (f"mail-address-minute:{email}", 1, cfg["mail_cooldown"]),
            (f"mail-address-hour:{email}", cfg["mail_per_hour"], 3600),
            (f"mail-address-day:{email}", cfg["mail_per_day"], 86400),
        ]
    )


def email_request_limits(request):
    cfg = settings.AUTH_GUARD_LIMITS
    ip = client_ip(request)
    consume(
        [
            (f"email-ip-minute:{ip}", cfg["email_ip_minute"], 60),
            (f"email-ip-hour:{ip}", cfg["email_ip_hour"], 3600),
        ]
    )


def session_digest(request):
    if not request.session.session_key:
        request.session.create()
    return digest(request.session.session_key)


def create_challenge(request, purpose):
    from PIL import Image, ImageDraw, ImageFont

    if purpose not in {"register", "resend", "password-reset", "login"}:
        raise ValidationError("验证码用途无效。")
    session_key = session_digest(request)
    cap = settings.AUTH_GUARD_LIMITS["captcha_minute"]
    consume(
        [
            (f"captcha-ip:{client_ip(request)}", cap, 60),
            (f"captcha-session:{session_key}", cap, 60),
        ]
    )
    answer = "".join(secrets.choice(ALPHABET) for _ in range(5))
    now = timezone.now()
    CaptchaChallenge.objects.filter(expires_at__lt=now).delete()
    RateBucket.objects.filter(expires_at__lt=now - timedelta(days=1)).delete()
    # A refresh invalidates the previous challenge for this browser and operation.
    CaptchaChallenge.objects.filter(session_digest=session_key, purpose=purpose).delete()
    challenge = CaptchaChallenge.objects.create(
        session_digest=session_key,
        purpose=purpose,
        answer_digest=digest(answer),
        expires_at=now + timedelta(minutes=5),
    )
    canvas = Image.new("RGB", (220, 72), "#f6f6f4")
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.load_default(size=33)
    for i, char in enumerate(answer):
        draw.text((14 + i * 39, 14 + secrets.randbelow(9)), char, font=font, fill="#252522")
    for _ in range(8):
        draw.line(
            [
                (secrets.randbelow(220), secrets.randbelow(72)),
                (secrets.randbelow(220), secrets.randbelow(72)),
            ],
            fill="#b7b7b2",
            width=1,
        )
    data = io.BytesIO()
    canvas.save(data, format="PNG")
    return {
        "challenge_id": str(challenge.pk),
        "image": "data:image/png;base64," + base64.b64encode(data.getvalue()).decode(),
        "expires_in": 300,
    }


def verify_challenge(request, purpose):
    raw_id = request.data.get("challenge_id")
    answer = str(request.data.get("captcha_answer", "")).strip().upper()
    if not raw_id or not answer:
        raise ValidationError({"captcha_answer": "请填写图形验证码。"})
    try:
        with transaction.atomic():
            row = (
                CaptchaChallenge.objects.select_for_update()
                .filter(pk=raw_id, session_digest=session_digest(request), purpose=purpose)
                .first()
            )
            valid = bool(
                row
                and row.expires_at > timezone.now()
                and hmac.compare_digest(row.answer_digest, digest(answer))
            )
            if row:
                row.delete()
    except (ValueError, TypeError):
        valid = False
    if not valid:
        raise ValidationError({"captcha_answer": "验证码错误或已过期，请换一张重试。"})


def login_key(request, email):
    return digest(f"login-failures:{client_ip(request)}:{email}")


def login_needs_captcha(request, email):
    row = RateBucket.objects.filter(
        key=login_key(request, email), expires_at__gt=timezone.now()
    ).first()
    return bool(row and row.count >= 3)


def record_failure(request, email):
    now = timezone.now()
    row, _ = RateBucket.objects.get_or_create(
        key=login_key(request, email), defaults={"expires_at": now + timedelta(minutes=10)}
    )
    with transaction.atomic():
        row = RateBucket.objects.select_for_update().get(pk=row.pk)
        if row.expires_at <= now:
            row.count = 0
            row.expires_at = now + timedelta(minutes=10)
        row.count += 1
        row.save()


class LoginRequestThrottle(BaseThrottle):
    def allow_request(self, request, view):
        email = str(request.data.get("email", "")).strip().lower()
        cap = settings.AUTH_GUARD_LIMITS["login_minute"]
        consume([(f"login-ip:{client_ip(request)}", cap, 60), (f"login-address:{email}", cap, 60)])
        return True
