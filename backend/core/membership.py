import calendar

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import OuterRef, Q, Subquery
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.cache import add_never_cache_headers
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import BasePermission, IsAdminUser, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Issue, MembershipRequest, Topic
from .services.featured import scored_items


def private_api(get_response):
    def handle(request):
        response = get_response(request)
        if request.path.startswith("/api/v1/"):
            add_never_cache_headers(response)
        return response
    return handle


class IsMember(BasePermission):
    message = "请先开通月会员。"

    def has_permission(self, request, view):
        return getattr(request.user, "is_member", False)


def visible_issues(user):
    published = Issue.objects.filter(status="published")
    if getattr(user, "member_plan", "free") == "all":
        return published
    latest = published.filter(topic_id=OuterRef("topic_id")).order_by("-period_start", "-pk")
    allowed = Q(pk=Subquery(latest.values("pk")[:1]))
    if getattr(user, "member_plan", "free") == "single":
        allowed |= Q(topic_id=user.member_topic_id)
    return published.filter(allowed)


def member_issues(user):
    if not getattr(user, "is_member", False):
        return Issue.objects.none()
    issues = Issue.objects.filter(status="published")
    return issues.filter(topic_id=user.member_topic_id) if user.member_topic_id else issues


class Application(serializers.Serializer):
    plan = serializers.ChoiceField(choices=["single", "all"])
    topic = serializers.PrimaryKeyRelatedField(queryset=Topic.objects.filter(enabled=True), required=False)

    def validate(self, attrs):
        if (attrs["plan"] == "single") != ("topic" in attrs):
            raise ValidationError("单栏会员请选一个栏目，全栏会员无需选择栏目。")
        return attrs


def validate_scope(user, topic_id):
    if user.is_member and user.member_topic_id != topic_id:
        raise ValidationError("有效期内可续订原方案，到期后可重新选择栏目或方案。")
    if topic_id and not Topic.objects.filter(pk=topic_id, enabled=True).exists():
        raise ValidationError("栏目已停用，请重新申请。")


def grant_month(user, row, now):
    validate_scope(user, row.topic_id)
    user.member_topic_id = row.topic_id
    user.member_until = next_month(max(user.member_until or now, now))
    user.save(update_fields=["member_until", "member_topic"])
    row.granted_until = user.member_until



def next_month(start):
    local = timezone.localtime(start)
    year = local.year + int(local.month == 12)
    month = local.month % 12 + 1
    day = min(local.day, calendar.monthrange(year, month)[1])
    return local.replace(year=year, month=month, day=day)


def state(user):
    last = MembershipRequest.objects.filter(user=user).order_by("-pk").first()
    return Response({"is_member": user.is_member, "member_until": user.member_until,
                     "member_plan": user.member_plan, "member_topic_id": user.member_topic_id,
                     "status": last.status if last else None,
                     "pending_topic": last.topic_id if last and last.status == "pending" else None,
                     "prices": {"single": 490, "all": 990}})


class Mine(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=dict)
    def get(self, request):
        return state(request.user)

    @extend_schema(request=Application, responses=dict)
    @transaction.atomic
    def post(self, request):
        user = get_user_model().objects.select_for_update().get(pk=request.user.pk)
        if not user.email_verified or not user.is_active:
            raise PermissionDenied("请先验证邮箱。")
        form = Application(data=request.data)
        form.is_valid(raise_exception=True)
        topic = form.validated_data.get("topic")
        topic_id = topic.pk if topic else None
        validate_scope(user, topic_id)
        row, _ = MembershipRequest.objects.get_or_create(
            user=user, status="pending", defaults={"topic": topic}
        )
        if row.topic_id != topic_id:
            return Response({"detail": "已有其他方案待审核。"}, status=409)
        return state(user)


class Queue(APIView):
    permission_classes = [IsAdminUser]

    @extend_schema(responses={"200": {"type": "array", "items": {"type": "object"}}})
    def get(self, request):
        rows = MembershipRequest.objects.filter(status="pending").select_related("user", "topic").order_by("pk")[:100]
        return Response([{"id": row.pk, "email": row.user.email, "topic": row.topic.name if row.topic_id else None, "created_at": row.created_at,
                          "member_until": row.user.member_until, "self": row.user_id == request.user.pk}
                         for row in rows])


class Decide(APIView):
    permission_classes = [IsAdminUser]

    @extend_schema(request=dict, responses=dict)
    @transaction.atomic
    def post(self, request, pk):
        action = request.data.get("action")
        if action not in ("approve", "reject"):
            raise ValidationError("请选择通过或驳回。")
        owner = get_object_or_404(MembershipRequest, pk=pk).user_id
        if owner == request.user.pk and action == "approve":
            raise PermissionDenied("请由其他管理员确认。")
        user = get_user_model().objects.select_for_update().get(pk=owner)
        row = get_object_or_404(MembershipRequest.objects.select_for_update(), pk=pk)
        if row.status != "pending":
            return Response({"detail": "该申请已处理，请刷新。"}, status=409)
        now = timezone.now()
        if action == "approve":
            if not user.is_active or not user.email_verified:
                raise ValidationError("账号不可用或邮箱未验证。")
            grant_month(user, row, now)
        row.status = "approved" if action == "approve" else "rejected"
        row.decided_by = request.user
        row.decided_at = now
        row.save()
        return state(user)


class Ranking(APIView):
    permission_classes = [IsMember]

    @extend_schema(parameters=[OpenApiParameter("issue", int)], responses={"200": {"type": "array", "items": {"type": "object"}}})
    def get(self, request):
        from .reading_api import annotated_items, public_item

        issues = member_issues(request.user)
        if "issue" in request.query_params:
            raw = request.query_params["issue"]
            if not raw.isascii() or not raw.isdigit() or len(raw) > 18:
                raise ValidationError("请选择有效刊期。")
            issue = get_object_or_404(issues, pk=int(raw))
        else:
            issue = issues.order_by("-period_start").first()
        if not issue:
            return Response([])
        rows = annotated_items().filter(issue__in=issues, issue__period_start=issue.period_start).select_related("analysis", "assessment")
        return Response([{**public_item(item), "score": rating.total}
                         for item, rating in scored_items(rows, weekly=True)])
