import uuid

from django.conf import settings
from django.core import signing
from django.db import connection, transaction
from django.db.models import Count, Exists, OuterRef, Prefetch, Q, Sum
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny, IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView

from .membership import IsMember, member_issues, visible_issues
from .models import (
    Analysis,
    APICall,
    Article,
    BudgetMonth,
    BudgetWeek,
    Delivery,
    Favorite,
    Issue,
    IssueItem,
    Run,
    Source,
    Subscription,
    Topic,
)
from .serializers import (
    AnalysisSerializer,
    ArticleSerializer,
    DeliverySerializer,
    EditItemInput,
    FavoriteSerializer,
    IssueIndexSerializer,
    IssueSerializer,
    RemoveItemInput,
    RunInput,
    RunSerializer,
    SourceSerializer,
    SubscriptionSerializer,
    TopicSerializer,
)
from .services.batch_publish import BatchInput, prepare_batch


class TopicsView(viewsets.ReadOnlyModelViewSet):
    permission_classes = [AllowAny]
    serializer_class = TopicSerializer
    queryset = (
        Topic.objects.filter(enabled=True)
        .annotate(
            has_published_issue=Exists(
                Issue.objects.filter(topic_id=OuterRef("pk"), status="published")
            )
        )
        .order_by("id")
    )


class ContentLabelsView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        responses=inline_serializer(
            name="ContentLabelCatalog",
            fields={
                "version": serializers.IntegerField(),
                "max_labels": serializers.IntegerField(),
                "labels": serializers.ListField(child=serializers.DictField()),
            },
        )
    )
    def get(self, request):
        from .services.content_labels import CATALOG

        return Response({"version": 1, "max_labels": 3, "labels": CATALOG})


class IssuesView(viewsets.ReadOnlyModelViewSet):
    permission_classes = [AllowAny]
    serializer_class = IssueSerializer

    def get_queryset(self):
        q = (
            visible_issues(self.request.user)
            .select_related("topic")
            .prefetch_related(
                Prefetch(
                    "items",
                    queryset=IssueItem.objects.select_related("reading").annotate(
                        favorite_count=Count(
                            "favorite", filter=Q(favorite__user__is_active=True), distinct=True
                        )
                    ),
                )
            )
            .order_by("-period_start", "-id")
        )
        if self.action == "list" and self.request.query_params.get("archive") == "1":
            q = q.filter(pk__in=member_issues(self.request.user))
        if self.request.query_params.get("topic"):
            q = q.filter(topic__slug=self.request.query_params["topic"])
        return q


    @extend_schema(responses=IssueIndexSerializer(many=True))
    @action(detail=False, methods=["get"], pagination_class=None)
    def editions(self, request):
        # Published metadata only: do not load every historical article to build the date picker.
        rows = visible_issues(self.request.user).select_related("topic").annotate(
            item_count=Count("items")
        ).order_by("-period_start", "-id")
        return Response(IssueIndexSerializer(rows, many=True).data)


class SubscriptionsView(
    viewsets.GenericViewSet,
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.DestroyModelMixin,
):
    serializer_class = SubscriptionSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Subscription.objects.none()
        return (
            Subscription.objects.filter(user=self.request.user)
            .select_related("topic")
            .order_by("id")
        )

    def create(self, request):
        data = self.get_serializer(data=request.data)
        data.is_valid(raise_exception=True)
        topic = data.validated_data["topic"]
        if not topic.enabled or not request.user.email_verified:
            raise ValidationError("主题不可用或邮箱未验证。")
        active = data.validated_data.get("active", True)
        with transaction.atomic():
            sub, created = Subscription.objects.get_or_create(
                user=request.user, topic=topic, defaults={"active": active}
            )
            sub = Subscription.objects.select_for_update().get(pk=sub.pk)
            if sub.active != active:
                sub.active = active
                if active:
                    sub.unsubscribe_key = uuid.uuid4()
                sub.save(update_fields=["active", "unsubscribe_key", "updated_at"])
        return Response(self.get_serializer(sub).data, status=201)

    def perform_destroy(self, instance):
        instance.active = False
        instance.save(update_fields=["active", "updated_at"])


class FavoritesView(
    viewsets.GenericViewSet,
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.DestroyModelMixin,
):
    permission_classes = [IsMember]
    serializer_class = FavoriteSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Favorite.objects.none()
        q = (
            Favorite.objects.filter(user=self.request.user, item__issue__in=member_issues(self.request.user))
            .select_related("item__reading", "item__issue__topic")
            .annotate(
                favorite_count=Count(
                    "item__favorite", filter=Q(item__favorite__user__is_active=True), distinct=True
                )
            )
        )
        search = self.request.query_params.get("q", "").strip()
        if len(search) > 100:
            raise ValidationError("搜索词最多100个字符。")
        if search:
            q = q.filter(item__reading__search_text__icontains=search)
        if not getattr(self, "_facets", False):
            from .services.content_labels import LABEL_BY_ID

            for key in ("field", "focus"):
                label = self.request.query_params.get(key)
                if label == "unclassified" and key == "field":
                    q = q.filter(item__reading__labels=[])
                elif label:
                    if label not in LABEL_BY_ID or LABEL_BY_ID[label]["group"] != key:
                        raise ValidationError("分类条件无效。")
                    q = q.filter(item__reading__labels__contains=[label])
        ordering = self.request.query_params.get("ordering", "-created_at")
        if ordering not in {"created_at", "-created_at"}:
            raise ValidationError("排序条件无效。")
        return q.order_by(ordering, "-id")

    @extend_schema(responses=dict)
    @action(detail=False, methods=["get"])
    def facets(self, request):
        self._facets = True
        counts = {}
        for labels in self.get_queryset().values_list("item__reading__labels", flat=True):
            for label in labels or ["unclassified"]:
                counts[label] = counts.get(label, 0) + 1
        return Response({"counts": counts})

    def create(self, request):
        data = self.get_serializer(data=request.data)
        data.is_valid(raise_exception=True)
        if not member_issues(request.user).filter(pk=data.validated_data["item"].issue_id).exists():
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("该栏目不在当前会员范围内。")
        favorite, _ = Favorite.objects.get_or_create(
            user=request.user, item=data.validated_data["item"]
        )
        # The filtered listing is not used here: an active search may exclude this item.
        favorite = (
            Favorite.objects.select_related("item__reading", "item__issue__topic")
            .annotate(
                favorite_count=Count(
                    "item__favorite", filter=Q(item__favorite__user__is_active=True), distinct=True
                )
            )
            .get(pk=favorite.pk)
        )
        return Response(self.get_serializer(favorite).data, status=201)


class TokenSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=1024)


@method_decorator(csrf_protect, name="dispatch")
class UnsubscribeView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(request=TokenSerializer, responses=dict)
    def post(self, request):
        data = TokenSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            payload = signing.loads(
                data.validated_data["token"], salt="unsubscribe", max_age=365 * 86400
            )
        except signing.BadSignature:
            raise ValidationError("退订链接无效或已过期。")
        sub = Subscription.objects.filter(pk=payload["id"], unsubscribe_key=payload["key"]).first()
        if not sub:
            raise ValidationError("退订链接已失效。")
        sub.active = False
        sub.save(update_fields=["active", "updated_at"])
        return Response({"detail": "已退订。"})


class AdminSources(
    viewsets.GenericViewSet,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
):
    permission_classes = [IsAdminUser]
    serializer_class = SourceSerializer
    queryset = Source.objects.prefetch_related("topics").order_by("id")


class AdminArticles(viewsets.ReadOnlyModelViewSet):
    permission_classes = [IsAdminUser]
    serializer_class = ArticleSerializer

    def get_queryset(self):
        q = Article.objects.prefetch_related("sources").order_by("-effective_at")
        if self.request.query_params.get("state"):
            q = q.filter(content_state=self.request.query_params["state"])
        if self.request.query_params.get("q"):
            q = q.filter(title__icontains=self.request.query_params["q"])
        return q


class AdminAnalyses(viewsets.ReadOnlyModelViewSet):
    permission_classes = [IsAdminUser]
    serializer_class = AnalysisSerializer
    queryset = Analysis.objects.select_related("article", "topic").order_by("-id")


class AdminRuns(viewsets.ReadOnlyModelViewSet):
    permission_classes = [IsAdminUser]
    serializer_class = RunSerializer
    queryset = Run.objects.order_by("-id")

    @extend_schema(request=RunInput, responses={202: RunSerializer})
    def create(self, request):
        from .services.jobs import enqueue

        data = RunInput(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        params = {"issue_id": v["issue"].pk} if v.get("issue") else {}
        if v["kind"] in {"analyze", "generate"}:
            if "article_ids" in v:
                params["article_ids"] = v["article_ids"]
            if v.get("allow_current_week"):
                params["allow_current_week"] = True
            if v.get("week_start"):
                params["week_start"] = v["week_start"].isoformat()
            if v.get("replace_draft"):
                params["replace_draft"] = True
        run = enqueue(v["kind"], topic=v.get("topic"), params=params)
        return Response(RunSerializer(run).data, status=202)


class AdminIssues(
    viewsets.GenericViewSet,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
):
    permission_classes = [IsAdminUser]
    serializer_class = IssueSerializer
    queryset = (
        Issue.objects.select_related("topic")
        .prefetch_related("items__reading")
        .order_by("-period_start", "-id")
    )

    def perform_update(self, serializer):
        with transaction.atomic():
            locked = Issue.objects.select_for_update().get(pk=serializer.instance.pk)
            if locked.status != "draft":
                raise ValidationError("仅允许编辑草稿。")
            from .services.issues import require_revision, with_cutoff

            require_revision(locked, self.request.headers.get("If-Match", "").strip('"'))
            serializer.instance = locked
            body = serializer.validated_data.get("body", locked.body)
            serializer.save(body=with_cutoff(locked, body))
            from .services.presentation import index_issue

            index_issue(locked)

    @extend_schema(request=BatchInput, responses=dict)
    @action(detail=False, methods=["post"], url_path="batch-publish")
    def batch_publish(self, request):
        data = BatchInput(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            return Response(prepare_batch(**data.validated_data))
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc

    @action(detail=True, methods=["post"])
    def publish(self, request, pk=None):
        revision = request.data.get("revision")
        if not isinstance(revision, str) or not revision:
            raise ValidationError("请先预览本期稿件和收件名单。")
        issue = self.get_object()
        try:
            prepare_batch([issue.pk], revision)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        return Response(self.get_serializer(self.get_object()).data)

    @transaction.atomic
    def _adjust_card(self, request, schema, remove=False):
        from .services.issues import adjust_card

        data = schema(data=request.data)
        data.is_valid(raise_exception=True)
        issue = adjust_card(
            self.get_object().pk,
            request.headers.get("If-Match", "").strip('"'),
            data.validated_data,
            remove=remove,
        )
        return Response(self.get_serializer(issue).data)

    @extend_schema(request=RemoveItemInput, responses=IssueSerializer)
    @action(detail=True, methods=["post"], url_path="remove-item")
    def remove_item(self, request, pk=None):
        return self._adjust_card(request, RemoveItemInput, remove=True)

    @extend_schema(request=EditItemInput, responses=IssueSerializer)
    @action(detail=True, methods=["post"], url_path="edit-item")
    def edit_item(self, request, pk=None):
        return self._adjust_card(request, EditItemInput)

    @action(detail=True, methods=["post"])
    def deliver(self, request, pk=None):
        from .services.jobs import enqueue

        issue = self.get_object()
        if issue.status != "published":
            raise ValidationError("先发布周刊。")
        return Response(
            RunSerializer(enqueue("deliver", params={"issue_id": issue.pk})).data, status=202
        )


class AdminDeliveries(viewsets.ReadOnlyModelViewSet):
    permission_classes = [IsAdminUser]
    serializer_class = DeliverySerializer
    queryset = Delivery.objects.order_by("-id")


class MetricsView(APIView):
    permission_classes = [IsAdminUser]

    @extend_schema(responses=dict)
    def get(self, request):
        calls = APICall.objects.exclude(status="denied")
        return Response(
            {
                "articles": Article.objects.count(),
                "issues": Issue.objects.filter(status="published").count(),
                "content_states": list(
                    Article.objects.values("content_state").annotate(count=Count("id"))
                ),
                "sources": list(
                    Source.objects.annotate(count=Count("articles")).values(
                        "id", "name", "count", "last_error", "last_success_at"
                    )
                ),
                "requests": calls.count(),
                "usage_unknown": calls.filter(input_tokens=None).count(),
                "tokens": calls.aggregate(input=Sum("input_tokens"), output=Sum("output_tokens")),
                "budgets": list(BudgetMonth.objects.values()),
                "weekly_budgets": list(BudgetWeek.objects.order_by("-week_start").values()),
                "budget_policy": {
                    "scope": "issue_week_all_topics", "weekly_limit": str(settings.AI_WEEK_BUDGET),
                    "monthly_limit": str(settings.AI_MONTH_BUDGET) if settings.AI_MONTH_BUDGET else None,
                },
                "ai_enabled": settings.AI_ENABLED,
                "scheduler_enabled": settings.SCHEDULER_ENABLED,
                "mail_mode": "smtp" if "smtp" in settings.EMAIL_BACKEND else "local-file",
                "worker_last_heartbeat": Run.objects.aggregate(
                    at=__import__("django.db.models", fromlist=["Max"]).Max("heartbeat_at")
                )["at"],
            }
        )


class HealthView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = []

    @extend_schema(responses=dict)
    def get(self, request):
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                cursor.fetchone()
        except Exception:
            return Response({"status": "unavailable"}, status=503)
        return Response({"status": "ok"})
