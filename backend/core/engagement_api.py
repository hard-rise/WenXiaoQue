import secrets

from accounts.protection import digest, limit
from django.conf import settings
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .membership import visible_issues
from .models import IssueItem
from .services.engagement import record_view, view_day

COOKIE = "wqx_reader"
SALT = "reading-viewer-v1"
MAX_AGE = 30 * 86400


class ViewResult(serializers.Serializer):
    view_count = serializers.IntegerField(min_value=0)
    counted = serializers.BooleanField()


class ReadingSession(APIView):
    permission_classes = [AllowAny]

    @extend_schema(responses=dict)
    def get(self, request):
        limit(request, "view-session", 30, 60)
        identity = request.get_signed_cookie(COOKIE, default=None, salt=SALT, max_age=MAX_AGE)
        response = Response({"ready": True})
        response["Cache-Control"] = "no-store"
        if not identity:
            response.set_signed_cookie(
                COOKIE,
                secrets.token_urlsafe(24),
                salt=SALT,
                max_age=MAX_AGE,
                httponly=True,
                secure=settings.SESSION_COOKIE_SECURE,
                samesite="Lax",
            )
        return response


@method_decorator(csrf_protect, name="dispatch")
class ItemView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(request=None, responses=ViewResult)
    def post(self, request, item_id):
        limit(request, "record-view", 120, 60)
        item = get_object_or_404(IssueItem, pk=item_id, issue__in=visible_issues(request.user))
        if request.user.is_authenticated and request.user.is_staff:
            return Response({"view_count": item.view_count, "counted": False})
        identity = request.get_signed_cookie(COOKIE, default=None, salt=SALT, max_age=MAX_AGE)
        if not identity:
            raise ValidationError("阅读状态已过期，请刷新页面后重试。")
        day = view_day()
        keys = [digest(f"view:{day}:browser:{identity}")]
        if request.user.is_authenticated:
            keys.append(digest(f"view:{day}:user:{request.user.pk}"))
        return Response(record_view(item.pk, keys, day))
