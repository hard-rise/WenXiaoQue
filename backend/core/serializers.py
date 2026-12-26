from rest_framework import serializers

from .models import (
    Analysis,
    Article,
    Delivery,
    Favorite,
    Issue,
    IssueItem,
    Run,
    Source,
    Subscription,
    Topic,
)
from .services.content_labels import CATALOG, normalize_labels
from .services.reading import BRIEF_LIMIT, REPORT_LIMIT, CopyProblem, ReaderCopy


class AnalysisSerializer(serializers.ModelSerializer):
    article_title = serializers.CharField(source="article.title", read_only=True)
    article_url = serializers.CharField(source="article.url", read_only=True)
    topic_name = serializers.CharField(source="topic.name", read_only=True)
    evidence = serializers.SerializerMethodField()

    def get_evidence(self, obj) -> dict:
        from .services.evidence import analysis_evidence

        return analysis_evidence(obj)

    class Meta:
        model = Analysis
        fields = [
            "id",
            "article",
            "article_title",
            "article_url",
            "topic",
            "topic_name",
            "status",
            "score",
            "importance",
            "summary",
            "quick_summary",
            "reason",
            "tags",
            "model",
            "evidence",
            "created_at",
        ]


class RemoveItemInput(serializers.Serializer):
    item_id = serializers.IntegerField(min_value=1)


class EditItemInput(RemoveItemInput):
    title = serializers.CharField(max_length=1000)
    summary = serializers.CharField(max_length=REPORT_LIMIT)
    relevance = serializers.CharField(max_length=2000)
    quick_summary = serializers.CharField(max_length=BRIEF_LIMIT, required=False, allow_blank=True)
    content_labels = serializers.ListField(
        child=serializers.ChoiceField(choices=[row["id"] for row in CATALOG]),
        required=False,
        max_length=3,
        allow_empty=True,
    )

    def validate(self, attrs):
        if "content_labels" in attrs:
            values = attrs["content_labels"]
            if len(normalize_labels(values)) != len(values):
                raise serializers.ValidationError(
                    {"content_labels": "标签不可重复，每个维度最多2个，总共最多3个。"}
                )
            attrs["content_labels"] = normalize_labels(values)
        try:
            copy = ReaderCopy(attrs.get("quick_summary") or None, attrs["summary"])
        except CopyProblem as exc:
            raise serializers.ValidationError({exc.field: exc.hint}) from exc
        attrs["summary"] = copy.summary
        if "quick_summary" in attrs:
            attrs["quick_summary"] = copy.quick_summary or ""
        return attrs


class TopicSerializer(serializers.ModelSerializer):
    has_published_issue = serializers.BooleanField(read_only=True, default=False)

    class Meta:
        model = Topic
        fields = ["id", "slug", "name", "description", "has_published_issue"]


class PublishedIssueTopicSerializer(TopicSerializer):
    # This serializer is used only within the published-edition index.
    has_published_issue = serializers.BooleanField(read_only=True, default=True)


class IssueIndexSerializer(serializers.ModelSerializer):
    topic = PublishedIssueTopicSerializer(read_only=True)
    item_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Issue
        fields = ["id", "title", "topic", "period_start", "period_end", "item_count"]


class ItemSerializer(serializers.ModelSerializer):
    reading = serializers.SerializerMethodField()
    favorite_count = serializers.IntegerField(read_only=True, default=0)

    def get_reading(self, obj) -> dict:
        try:
            return obj.reading.data
        except AttributeError:
            from .services.presentation import reading_cards

            cache = self.context.setdefault("_reading_by_issue", {})
            if obj.issue_id not in cache:
                cache[obj.issue_id] = {row.pk: data for row, data in reading_cards(obj.issue)}
            return cache[obj.issue_id].get(obj.pk, {})

    class Meta:
        model = IssueItem
        fields = ["id", "position", "snapshot", "reading", "favorite_count", "view_count"]


class IssueSerializer(serializers.ModelSerializer):
    topic = TopicSerializer(read_only=True)
    items = ItemSerializer(many=True, read_only=True)
    delivery_run = serializers.SerializerMethodField()

    revision = serializers.SerializerMethodField()

    def get_revision(self, obj) -> str | None:
        from .services.issues import issue_revision

        user = getattr(self.context.get("request"), "user", None)
        return issue_revision(obj) if user and user.is_staff and obj.status == "draft" else None

    def get_delivery_run(self, obj) -> dict | None:
        request = self.context.get("request")
        if not request or not request.user.is_staff:
            return None
        run = Run.objects.filter(schedule_key=f"issue:{obj.pk}:publish-mail").first()
        return {"id": run.pk, "status": run.status} if run else None

    class Meta:
        model = Issue
        fields = [
            "id",
            "topic",
            "title",
            "period_start",
            "period_end",
            "status",
            "body",
            "coverage",
            "published_at",
            "items",
            "delivery_run",
            "revision",
        ]
        read_only_fields = [
            "id",
            "topic",
            "period_start",
            "period_end",
            "status",
            "coverage",
            "published_at",
            "items",
        ]


class SourceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Source
        fields = [
            "id",
            "name",
            "url",
            "kind",
            "enabled",
            "extract_full",
            "topics",
            "last_success_at",
            "last_error",
        ]
        read_only_fields = ["id", "url", "kind", "last_success_at", "last_error"]


class ArticleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Article
        fields = [
            "id",
            "url",
            "title",
            "content",
            "content_state",
            "published_at",
            "effective_at",
            "time_basis",
            "publication_status",
            "sources",
        ]


class RunSerializer(serializers.ModelSerializer):
    class Meta:
        model = Run
        fields = [
            "id",
            "kind",
            "status",
            "topic",
            "params",
            "report",
            "created_at",
            "started_at",
            "finished_at",
            "heartbeat_at",
            "error",
        ]
        read_only_fields = fields


class RunInput(serializers.Serializer):
    kind = serializers.ChoiceField(choices=["collect", "analyze", "generate", "deliver"])
    topic = serializers.PrimaryKeyRelatedField(
        queryset=Topic.objects.filter(enabled=True), required=False
    )
    issue = serializers.PrimaryKeyRelatedField(
        queryset=Issue.objects.filter(status="published"), required=False
    )
    week_start = serializers.DateField(required=False, help_text="北京时间，已结束自然周的星期一。")
    replace_draft = serializers.BooleanField(required=False, default=False)
    allow_current_week = serializers.BooleanField(required=False, default=False)
    article_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1), required=False, allow_empty=False, max_length=50,
        help_text="管理员手动选题；仍执行来源、正文、周期和AI相关性检查。",
    )

    def validate(self, attrs):
        from .services.periods import issue_period

        if "article_ids" in attrs:
            if attrs["kind"] != "analyze":
                raise serializers.ValidationError({"article_ids": "仅分析任务可指定文章。"})
            ids = attrs["article_ids"]
            if len(ids) != len(set(ids)) or Article.objects.filter(pk__in=ids).count() != len(ids):
                raise serializers.ValidationError({"article_ids": "文章不可重复且必须存在。"})
        if attrs["allow_current_week"] and (attrs["kind"] not in {"analyze", "generate"} or "week_start" not in attrs):
            raise serializers.ValidationError("本周截稿需要指定分析或生成周期。")
        if attrs["kind"] not in {"analyze", "generate"} and "week_start" in attrs:
            raise serializers.ValidationError("只有分析或生成周刊任务可以指定周期。")
        if attrs["kind"] != "generate" and attrs["replace_draft"]:
            raise serializers.ValidationError("只有生成周刊任务可以重建草稿。")
        if attrs["kind"] == "generate" and not attrs.get("topic"):
            raise serializers.ValidationError("生成周刊需要主题。")
        if attrs["kind"] == "generate" or "week_start" in attrs:
            try:
                issue_period(attrs.get("week_start"), allow_current=attrs["allow_current_week"])
            except ValueError as exc:
                raise serializers.ValidationError({"week_start": str(exc)}) from exc
        if attrs["kind"] == "deliver" and not attrs.get("issue"):
            raise serializers.ValidationError("分发需要已发布周刊。")
        return attrs


class SubscriptionSerializer(serializers.ModelSerializer):
    topic_name = serializers.CharField(source="topic.name", read_only=True)

    class Meta:
        model = Subscription
        fields = ["id", "topic", "topic_name", "active"]
        read_only_fields = ["id", "topic_name"]


class FavoriteSerializer(serializers.ModelSerializer):
    view_count = serializers.IntegerField(source="item.view_count", read_only=True)
    snapshot = serializers.JSONField(source="item.snapshot", read_only=True)
    reading = serializers.JSONField(source="item.reading.data", read_only=True)
    topic = serializers.CharField(source="item.issue.topic.slug", read_only=True)
    topic_name = serializers.CharField(source="item.issue.topic.name", read_only=True)
    favorite_count = serializers.IntegerField(read_only=True, default=0)
    issue_id = serializers.IntegerField(source="item.issue_id", read_only=True)
    item = serializers.PrimaryKeyRelatedField(
        queryset=IssueItem.objects.filter(issue__status="published")
    )

    class Meta:
        model = Favorite
        fields = [
            "id",
            "item",
            "snapshot",
            "issue_id",
            "created_at",
            "reading",
            "topic",
            "topic_name",
            "favorite_count",
            "view_count",
        ]
        read_only_fields = ["id", "created_at"]


class DeliverySerializer(serializers.ModelSerializer):
    class Meta:
        model = Delivery
        fields = ["id", "issue", "user", "status", "attempts", "sent_at", "error"]
