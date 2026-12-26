from django.db.models import Count, Q
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny, IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import FeaturedEdition, Issue, IssueItem, ItemAssessment
from .services.featured import automatic_items
from .services.importance import DIMENSIONS, RUBRIC, normalize_assessment, total_score
from .services.periods import issue_period
from .services.presentation import index_issue, reading_cards


def annotated_items():
    return IssueItem.objects.select_related("reading", "issue__topic", "article").annotate(
        favorite_count=Count("favorite", filter=Q(favorite__user__is_active=True), distinct=True)
    )


def public_item(item):
    try:
        reading = item.reading.data
    except Exception:
        reading = dict((row.pk, data) for row, data in reading_cards(item.issue)).get(item.pk, {})
    return {
        "id": item.pk,
        "issue_id": item.issue_id,
        "topic": item.issue.topic.slug,
        "topic_name": item.issue.topic.name,
        "reading": reading,
        "snapshot": item.snapshot,
        "favorite_count": getattr(item, "favorite_count", 0),
        "view_count": item.view_count,
    }


def edition_data(edition, admin=False):
    if edition is None:
        return None
    entries = []
    for entry in edition.entries.all():
        item = annotated_items().get(pk=entry.item_id)
        if not admin and (item.issue.status != "published" or item.issue.period_start != edition.period_start):
            continue
        record = {
            **public_item(item),
            "position": entry.position,
            "cover": entry.cover,
            "reason": entry.assessment_snapshot["reason"],
        }
        if admin:
            record["assessment"] = entry.assessment_snapshot
        entries.append(record)
    return {
        "id": edition.pk,
        "period_start": edition.period_start,
        "period_end": edition.period_end,
        "published_at": edition.published_at,
        "status": edition.status,
        "entries": entries,
    }


def latest_selection():
    latest = (
        Issue.objects.filter(status="published").order_by("-period_start", "-published_at").first()
    )
    manual = FeaturedEdition.objects.filter(status="published").order_by("-period_start").first()
    if not latest:
        return None
    if manual and manual.period_start == latest.period_start:
        return edition_data(manual)
    rows = (
        annotated_items()
        .filter(issue__period_start=latest.period_start, issue__status="published")
        .select_related("analysis", "assessment")
    )
    selected = automatic_items(rows)
    if not selected:
        return None
    covers = {"math", "company", "computing", "medicine", "education", "science", "industry"}
    return {
        "id": f"auto-{latest.period_start.date()}-{latest.pk}",
        "period_start": latest.period_start,
        "period_end": latest.period_end,
        "published_at": latest.published_at,
        "status": "published",
        "entries": [
            {
                **public_item(item),
                "position": position,
                "cover": next((x for x in item.reading.labels if x in covers), "computing"),
                "reason": item.reading.data["brief"],
            }
            for position, item in enumerate(selected, 1)
        ],
    }


class FeaturedView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(responses=dict)
    def get(self, request):
        return Response({"edition": latest_selection()})


class AssessmentInput(serializers.Serializer):
    scores = serializers.DictField(child=serializers.IntegerField(min_value=0, max_value=5))
    reasons = serializers.DictField(child=serializers.CharField(max_length=300))
    event_key = serializers.CharField(max_length=120)
    reason = serializers.CharField(max_length=50)
    excluded = serializers.BooleanField(default=False)
    exclusion_reason = serializers.CharField(max_length=200, allow_blank=True, required=False)

    def validate(self, attrs):
        if not normalize_assessment(attrs):
            raise serializers.ValidationError("请完整填写五个维度的评分及依据。")
        if attrs["excluded"] and not attrs.get("exclusion_reason", "").strip():
            raise serializers.ValidationError("排除候选时请填写原因。")
        return attrs


class WeekInput(serializers.Serializer):
    week_start = serializers.DateField()
    allow_current_week = serializers.BooleanField(default=False)


class AdminFeatured(viewsets.ViewSet):
    permission_classes = [IsAdminUser]
    lookup_value_converter = "int"
    queryset = FeaturedEdition.objects.none()

    @extend_schema(parameters=[OpenApiParameter("week_start", str)], responses=dict)
    def list(self, request):
        try:
            start, end = issue_period(
                request.query_params.get("week_start"),
                allow_current=request.query_params.get("allow_current_week") == "true",
            )
        except ValueError as exc:
            raise ValidationError(str(exc))
        rows = (
            annotated_items()
            .filter(issue__status="published", issue__period_start=start)
            .select_related("analysis")
        )
        result = []
        for item in rows:
            data = public_item(item)
            a = ItemAssessment.objects.filter(item=item).first()
            data["suggestion"] = item.analysis.importance
            data["assessment"] = (
                {
                    "scores": a.scores,
                    "reasons": a.reasons,
                    "event_key": a.event_key,
                    "reason": a.reason,
                    "excluded": a.excluded,
                    "exclusion_reason": a.exclusion_reason,
                    "total": a.total,
                }
                if a
                else None
            )
            result.append(data)
        edition = FeaturedEdition.objects.filter(period_start=start).first()
        return Response(
            {
                "period_start": start,
                "period_end": end,
                "candidates": result,
                "rubric": RUBRIC,
                "weights": DIMENSIONS,
                "edition": edition_data(edition, True),
            }
        )

    @extend_schema(request=AssessmentInput, responses=dict)
    @action(detail=True, methods=["post"], url_path="assess")
    def assess(self, request, pk=None):
        from django.db import transaction

        data = AssessmentInput(data=request.data)
        data.is_valid(raise_exception=True)
        with transaction.atomic():
            item = (
                IssueItem.objects.select_for_update()
                .select_related("issue")
                .filter(pk=pk, issue__status="published")
                .first()
            )
            if not item:
                raise ValidationError("条目不存在或尚未发布。")
            index_issue(item.issue)
            item.refresh_from_db()
            ItemAssessment.objects.update_or_create(
                item=item,
                defaults={
                    **data.validated_data,
                    "total": total_score(data.validated_data),
                    "reviewed_digest": item.reading.digest,
                    "reviewed_by": request.user,
                },
            )
        return Response({"detail": "评分已保存；不会自动修改已发布的首页精选。"})

    @extend_schema(request=WeekInput, responses=dict)
    @action(detail=False, methods=["post"])
    def prepare(self, request):
        from .services.featured import prepare_edition

        data = WeekInput(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            edition = prepare_edition(
                data.validated_data["week_start"],
                allow_current=data.validated_data["allow_current_week"],
            )
        except ValueError as exc:
            raise ValidationError(str(exc))
        return Response(edition_data(edition, True))

    @extend_schema(request=None, responses=dict)
    @action(detail=True, methods=["post"])
    def publish(self, request, pk=None):
        from .services.featured import publish_edition

        if not FeaturedEdition.objects.filter(pk=pk).exists():
            raise ValidationError("精选期次不存在。")
        try:
            edition = publish_edition(pk)
        except ValueError as exc:
            raise ValidationError(str(exc))
        return Response(edition_data(edition, True))
