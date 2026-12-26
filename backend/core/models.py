import hashlib
import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q


class Timestamped(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class Topic(Timestamped):
    slug = models.SlugField(unique=True)
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    enabled = models.BooleanField(default=True)
    config = models.JSONField(default=dict)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        db_table = "topics"

    def __str__(self):
        return self.name


class Source(Timestamped):
    name = models.CharField(max_length=150)
    url = models.URLField(max_length=2000)
    url_hash = models.CharField(max_length=64, unique=True, editable=False)
    kind = models.CharField(max_length=20, default="rss")
    enabled = models.BooleanField(default=False)
    extract_full = models.BooleanField(default=True)
    topics = models.ManyToManyField(Topic, related_name="sources", db_table="source_topics")
    last_success_at = models.DateTimeField(null=True, blank=True)
    last_error = models.CharField(max_length=200, blank=True)

    class Meta:
        db_table = "sources"

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        self.url_hash = hashlib.sha256(self.url.encode("utf-8")).hexdigest()
        super().save(*args, **kwargs)


class Article(Timestamped):
    url = models.TextField()
    url_hash = models.CharField(max_length=64, unique=True)
    title = models.CharField(max_length=1000)
    content = models.TextField(blank=True)
    content_hash = models.CharField(max_length=64)
    content_state = models.CharField(max_length=20, default="title_only")
    published_at = models.DateTimeField(null=True, blank=True)
    effective_at = models.DateTimeField(db_index=True)
    time_basis = models.CharField(max_length=20, default="published")
    publication_status = models.CharField(max_length=20, default="unknown")
    metadata = models.JSONField(default=dict)
    sources = models.ManyToManyField(Source, through="ArticleSource", related_name="articles")

    class Meta:
        db_table = "articles"


class ArticleSource(Timestamped):
    article = models.ForeignKey(Article, on_delete=models.PROTECT)
    source = models.ForeignKey(Source, on_delete=models.PROTECT)

    class Meta:
        db_table = "article_sources"
        constraints = [
            models.UniqueConstraint(fields=["article", "source"], name="uq_article_source")
        ]


class Run(Timestamped):
    kind = models.CharField(max_length=20)
    status = models.CharField(max_length=24, default="queued", db_index=True)
    topic = models.ForeignKey(Topic, null=True, blank=True, on_delete=models.PROTECT)
    params = models.JSONField(default=dict)
    report = models.JSONField(default=dict)
    active_key = models.CharField(max_length=180, null=True, unique=True)
    schedule_key = models.CharField(max_length=180, null=True, unique=True)
    started_at = models.DateTimeField(null=True)
    finished_at = models.DateTimeField(null=True)
    heartbeat_at = models.DateTimeField(null=True)
    error = models.CharField(max_length=300, blank=True)

    class Meta:
        db_table = "runs"


class Analysis(Timestamped):
    article = models.ForeignKey(Article, on_delete=models.PROTECT, related_name="analyses")
    topic = models.ForeignKey(Topic, on_delete=models.PROTECT)
    run = models.ForeignKey(Run, on_delete=models.PROTECT)
    status = models.CharField(max_length=20, default="pending")
    fingerprint = models.CharField(max_length=64)
    cache_key = models.CharField(max_length=64, null=True, unique=True)
    model = models.CharField(max_length=100)
    prompt_version = models.CharField(max_length=40)
    topic_version = models.PositiveIntegerField()
    score = models.FloatField(null=True)
    importance = models.JSONField(default=dict, blank=True)
    summary = models.TextField(blank=True)
    quick_summary = models.CharField(max_length=50, blank=True, default="")
    reason = models.TextField(blank=True)
    tags = models.JSONField(default=list)
    input_snapshot = models.JSONField(default=dict)

    class Meta:
        db_table = "analyses"
        constraints = [
            models.CheckConstraint(
                condition=Q(score__isnull=True) | Q(score__gte=0, score__lte=10),
                name="analysis_score_range",
            )
        ]
        indexes = [models.Index(fields=["topic", "status", "created_at"])]


class Issue(Timestamped):
    topic = models.ForeignKey(Topic, on_delete=models.PROTECT)
    period_start = models.DateTimeField()
    period_end = models.DateTimeField()
    title = models.CharField(max_length=200)
    status = models.CharField(max_length=20, default="draft", db_index=True)
    body = models.TextField(blank=True)
    coverage = models.JSONField(default=dict)
    published_at = models.DateTimeField(null=True)

    class Meta:
        db_table = "issues"
        constraints = [
            models.UniqueConstraint(fields=["topic", "period_start"], name="uq_topic_week")
        ]


class IssueItem(models.Model):
    issue = models.ForeignKey(Issue, on_delete=models.PROTECT, related_name="items")
    article = models.ForeignKey(Article, on_delete=models.PROTECT)
    analysis = models.ForeignKey(Analysis, on_delete=models.PROTECT)
    position = models.PositiveIntegerField()
    snapshot = models.JSONField(default=dict)
    view_count = models.PositiveBigIntegerField(default=0)

    class Meta:
        db_table = "issue_items"
        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(fields=["issue", "position"], name="uq_issue_position"),
            models.UniqueConstraint(fields=["issue", "article"], name="uq_issue_article"),
        ]


class ItemViewReceipt(models.Model):
    item = models.ForeignKey(IssueItem, on_delete=models.CASCADE)
    day = models.DateField(db_index=True)
    viewer_digest = models.CharField(max_length=64)

    class Meta:
        db_table = "item_view_receipts"
        constraints = [
            models.UniqueConstraint(
                fields=["item", "day", "viewer_digest"], name="uq_item_day_viewer"
            )
        ]


class Subscription(Timestamped):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    topic = models.ForeignKey(Topic, on_delete=models.PROTECT)
    active = models.BooleanField(default=True)
    unsubscribe_key = models.UUIDField(default=uuid.uuid4)

    class Meta:
        db_table = "subscriptions"
        constraints = [models.UniqueConstraint(fields=["user", "topic"], name="uq_user_topic")]


class Favorite(Timestamped):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    item = models.ForeignKey(IssueItem, on_delete=models.PROTECT)

    class Meta:
        db_table = "favorites"
        constraints = [models.UniqueConstraint(fields=["user", "item"], name="uq_user_favorite")]


class Delivery(Timestamped):
    issue = models.ForeignKey(Issue, on_delete=models.PROTECT)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    status = models.CharField(max_length=20, default="pending", db_index=True)
    message_id = models.UUIDField(default=uuid.uuid4)
    attempts = models.PositiveIntegerField(default=0)
    sent_at = models.DateTimeField(null=True)
    error = models.CharField(max_length=200, blank=True)

    class Meta:
        db_table = "deliveries"
        constraints = [models.UniqueConstraint(fields=["issue", "user"], name="uq_issue_user")]


class BudgetMonth(models.Model):
    month = models.CharField(max_length=7, primary_key=True)
    limit = models.DecimalField(max_digits=12, decimal_places=6, default=30, null=True, blank=True)
    spent = models.DecimalField(max_digits=12, decimal_places=6, default=0)

    class Meta:
        db_table = "budget_months"


class BudgetWeek(models.Model):
    week_start = models.DateField(primary_key=True)
    limit = models.DecimalField(max_digits=12, decimal_places=6, default=20)
    spent = models.DecimalField(max_digits=12, decimal_places=6, default=0)

    class Meta:
        db_table = "budget_weeks"


class APICall(Timestamped):
    budget_week = models.ForeignKey(BudgetWeek, null=True, on_delete=models.PROTECT)
    run = models.ForeignKey(Run, on_delete=models.PROTECT)
    analysis = models.ForeignKey(Analysis, null=True, on_delete=models.PROTECT)
    stage = models.CharField(max_length=30)
    status = models.CharField(max_length=20, default="reserved")
    model = models.CharField(max_length=100)
    input_tokens = models.PositiveIntegerField(null=True)
    output_tokens = models.PositiveIntegerField(null=True)
    reserved_cost = models.DecimalField(max_digits=12, decimal_places=6)
    accounted_cost = models.DecimalField(max_digits=12, decimal_places=6)
    price_snapshot = models.JSONField(default=dict)
    error = models.CharField(max_length=150, blank=True)

    class Meta:
        db_table = "api_calls"
        indexes = [models.Index(fields=["created_at", "status"])]


class ItemReading(models.Model):
    item = models.OneToOneField(IssueItem, on_delete=models.CASCADE, related_name="reading")
    data = models.JSONField(default=dict)
    labels = models.JSONField(default=list)
    search_text = models.TextField()
    version = models.PositiveIntegerField(default=1)
    digest = models.CharField(max_length=64)

    class Meta:
        db_table = "item_readings"


class ItemAssessment(Timestamped):
    item = models.OneToOneField(IssueItem, on_delete=models.CASCADE, related_name="assessment")
    scores = models.JSONField(default=dict)
    reasons = models.JSONField(default=dict)
    total = models.PositiveIntegerField(default=0)
    event_key = models.CharField(max_length=120)
    reason = models.CharField(max_length=50)
    excluded = models.BooleanField(default=False)
    exclusion_reason = models.CharField(max_length=200, blank=True)
    reviewed_digest = models.CharField(max_length=64)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)

    class Meta:
        db_table = "item_assessments"


class FeaturedEdition(Timestamped):
    period_start = models.DateTimeField(unique=True)
    period_end = models.DateTimeField()
    status = models.CharField(max_length=20, default="draft")
    published_at = models.DateTimeField(null=True)

    class Meta:
        db_table = "featured_editions"


class FeaturedEntry(models.Model):
    edition = models.ForeignKey(FeaturedEdition, on_delete=models.CASCADE, related_name="entries")
    item = models.ForeignKey(IssueItem, on_delete=models.PROTECT)
    position = models.PositiveIntegerField()
    assessment_snapshot = models.JSONField()
    cover = models.CharField(max_length=30, default="computing")

    class Meta:
        db_table = "featured_entries"
        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(fields=["edition", "position"], name="uq_featured_position"),
            models.UniqueConstraint(fields=["edition", "item"], name="uq_featured_item"),
        ]


class MembershipRequest(models.Model):
    topic = models.ForeignKey(Topic, null=True, on_delete=models.PROTECT, related_name="+")
    manual_grant = models.BooleanField(default=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    status = models.CharField(max_length=12, default="pending", db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    granted_until = models.DateTimeField(null=True)

    class Meta:
        db_table = "membership_requests"
