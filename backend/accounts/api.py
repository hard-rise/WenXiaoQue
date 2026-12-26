import hashlib
import logging
import smtplib

from django.conf import settings
from django.contrib.auth import authenticate, login, logout, password_validation
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.middleware.csrf import get_token
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .mail_policy import outbound_recipient_error
from .models import ActionToken, RateBucket, User
from .protection import (
    LoginRequestThrottle,
    create_challenge,
    email_request_limits,
    limit,
    login_key,
    login_needs_captcha,
    mail_limits,
    record_failure,
    verify_challenge,
)

logger = logging.getLogger(__name__)
ACTION_EMAIL_DETAIL = "如该邮箱符合操作条件，请留意收件箱和垃圾邮件中的相关邮件。"


class Credentials(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, trim_whitespace=False, max_length=128)


class CaptchaCredentials(Credentials):
    challenge_id = serializers.UUIDField()
    captcha_answer = serializers.CharField(max_length=20, write_only=True)


class CaptchaEmailInput(serializers.Serializer):
    email = serializers.EmailField()
    challenge_id = serializers.UUIDField()
    captcha_answer = serializers.CharField(max_length=20, write_only=True)


class LoginCredentials(Credentials):
    challenge_id = serializers.UUIDField(required=False)
    captcha_answer = serializers.CharField(max_length=20, required=False, write_only=True)


class TokenInput(serializers.Serializer):
    token = serializers.CharField(max_length=256)


class PasswordResetInput(TokenInput):
    password = serializers.CharField(write_only=True, trim_whitespace=False, max_length=128)


class EmailInput(serializers.Serializer):
    email = serializers.EmailField()


class UserOutput(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "email", "email_verified", "mail_enabled", "is_staff", "is_member", "member_until", "member_topic_id", "member_plan"]
        read_only_fields = ["id", "email", "email_verified", "is_staff", "is_member", "member_until", "member_topic_id", "member_plan"]

    def validate_mail_enabled(self, value):
        if value and self.instance and outbound_recipient_error(self.instance.email):
            raise serializers.ValidationError("此账号使用测试邮箱，无法接收真实邮件。")
        return value


def validate_password(value, user=None):
    try:
        password_validation.validate_password(value, user)
    except DjangoValidationError as exc:
        raise ValidationError({"password": list(exc.messages)})


def send_action(user, purpose):
    with transaction.atomic():
        user = User.objects.select_for_update().get(pk=user.pk)
        recipient_error = outbound_recipient_error(user.email)
        if recipient_error:
            logger.warning(
                "Action email blocked: purpose=%s user_id=%s reason=%s",
                purpose,
                user.pk,
                recipient_error,
            )
            return False
        token = ActionToken.issue(user, purpose)
    route = "verify-email" if purpose == "verify" else "reset-password"
    subject = "闻小鹊：验证邮箱" if purpose == "verify" else "闻小鹊：重置密码"
    # Fragment keeps the bearer token out of HTTP access logs and Referer headers.
    url = f"{settings.PUBLIC_BASE_URL}/{route}#token={token}"
    try:
        sent = send_mail(
            subject,
            f"请打开链接并在页面确认：\n{url}\n如非本人操作请忽略。",
            settings.DEFAULT_FROM_EMAIL,
            [user.email],
        )
    except (OSError, smtplib.SMTPException) as exc:
        logger.warning(
            "Action email failed: purpose=%s user_id=%s error=%s",
            purpose,
            user.pk,
            type(exc).__name__,
        )
        return False
    if sent != 1:
        logger.warning(
            "Action email not accepted: purpose=%s user_id=%s count=%s", purpose, user.pk, sent
        )
        return False
    return True


@method_decorator(csrf_protect, name="dispatch")
class PublicAuth(APIView):
    permission_classes = [AllowAny]
    throttle_classes = []


class CSRFView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(responses=dict)
    def get(self, request):
        return Response({"csrfToken": get_token(request)})


class CaptchaView(PublicAuth):
    @extend_schema(responses=dict)
    def get(self, request):
        response = Response(create_challenge(request, request.query_params.get("purpose", "")))
        response["Cache-Control"] = "no-store"
        return response


class RegisterView(PublicAuth):
    @extend_schema(request=CaptchaCredentials, responses=dict)
    def post(self, request):
        email_request_limits(request)
        data = CaptchaCredentials(data=request.data)
        data.is_valid(raise_exception=True)
        verify_challenge(request, "register")
        email = data.validated_data["email"].strip().lower()
        mail_limits(request, email)
        validate_password(data.validated_data["password"], User(email=email))
        try:
            with transaction.atomic():
                user = User.objects.create_user(email, data.validated_data["password"])
        except IntegrityError:
            user = User.objects.filter(email=email, is_active=True, email_verified=False).first()
        if user:
            send_action(user, "verify")
        return Response({"detail": ACTION_EMAIL_DETAIL}, status=202)


class VerifyView(PublicAuth):
    purpose = "verify"
    token_input = TokenInput

    @extend_schema(request=TokenInput, responses=dict)
    def post(self, request):
        limit(request, "verify-token", 20, 60)
        data = self.token_input(data=request.data)
        data.is_valid(raise_exception=True)
        digest = hashlib.sha256(data.validated_data["token"].encode()).hexdigest()
        with transaction.atomic():
            token = (
                ActionToken.objects.select_for_update()
                .filter(
                    digest=digest, purpose=self.purpose, used_at=None, expires_at__gt=timezone.now()
                )
                .first()
            )
            if token is None:
                raise ValidationError("链接无效、已使用或已过期。")
            user = User.objects.select_for_update().get(pk=token.user_id)
            if self.purpose == "verify":
                user.email_verified = True
            else:
                password = data.validated_data.get("password", "")
                validate_password(password, user)
                user.set_password(password)
            user.save()
            token.used_at = timezone.now()
            token.save(update_fields=["used_at"])
        return Response({"detail": "操作成功。"})


class ResetConfirmView(VerifyView):
    purpose = "reset"
    token_input = PasswordResetInput

    @extend_schema(request=PasswordResetInput, responses=dict)
    def post(self, request):
        return super().post(request)


class EmailActionView(PublicAuth):
    purpose = "reset"

    @extend_schema(request=CaptchaEmailInput, responses=dict)
    def post(self, request):
        email_request_limits(request)
        data = CaptchaEmailInput(data=request.data)
        data.is_valid(raise_exception=True)
        verify_challenge(request, "resend" if self.purpose == "verify" else "password-reset")
        mail_limits(request, data.validated_data["email"].strip().lower())
        user = User.objects.filter(
            email=data.validated_data["email"].strip().lower(), is_active=True
        ).first()
        if user and (self.purpose != "verify" or not user.email_verified):
            send_action(user, self.purpose)
        return Response({"detail": ACTION_EMAIL_DETAIL}, status=202)


class ResendView(EmailActionView):
    purpose = "verify"


class LoginView(PublicAuth):
    throttle_classes = [LoginRequestThrottle]

    @extend_schema(request=LoginCredentials, responses=UserOutput)
    def post(self, request):
        data = LoginCredentials(data=request.data)
        data.is_valid(raise_exception=True)
        email = data.validated_data["email"].strip().lower()
        if login_needs_captcha(request, email):
            if not request.data.get("challenge_id"):
                return Response(
                    {"error": {"details": "请完成图形验证码后登录。", "code": "captcha_required"}},
                    status=400,
                )
            verify_challenge(request, "login")
        user = authenticate(
            request,
            email=data.validated_data["email"].strip().lower(),
            password=data.validated_data["password"],
        )
        if not user or not user.email_verified:
            record_failure(request, email)
            return Response(
                {
                    "error": {
                        "details": "账号、密码或邮箱验证状态不正确。",
                        "code": "captcha_required"
                        if login_needs_captcha(request, email)
                        else "invalid_login",
                    }
                },
                status=400,
            )
        RateBucket.objects.filter(key=login_key(request, email)).delete()
        login(request, user)
        return Response(UserOutput(user).data)


class LogoutView(APIView):
    @extend_schema(request=None, responses=dict)
    def post(self, request):
        logout(request)
        return Response({"detail": "已退出。"})


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=UserOutput)
    def get(self, request):
        return Response(UserOutput(request.user).data)

    @extend_schema(request=UserOutput, responses=UserOutput)
    def patch(self, request):
        data = UserOutput(request.user, data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        if "mail_enabled" in data.validated_data:
            request.user.mail_enabled = data.validated_data["mail_enabled"]
            request.user.save(update_fields=["mail_enabled"])
        request.user.refresh_from_db()
        return Response(UserOutput(request.user).data)
