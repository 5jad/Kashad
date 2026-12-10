from django.conf import settings
from django.db import models

from apps.core.models import BaseModel
from apps.execution.models import Task
from apps.projects.models import Project


class AIKind(models.TextChoices):
    PRE_REVIEW = "pre_review", "مراجعة آلية مسبقة"
    TASK_DRAFT = "task_draft", "مسودة تاسكات"
    ASSISTANT = "assistant", "المساعد التعليمي"
    PRICE_HINT = "price_hint", "اقتراح سعر"


class AIUsage(BaseModel):
    """One row per Claude request: who asked, what it cost. Design §9.2: cost is logged per request."""

    kind = models.CharField(max_length=12, choices=AIKind)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    project = models.ForeignKey(Project, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    model = models.CharField(max_length=60)
    input_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)
    cache_read_tokens = models.PositiveIntegerField(default=0)
    cache_write_tokens = models.PositiveIntegerField(default=0)
    cost_usd = models.DecimalField(max_digits=10, decimal_places=6, default=0)
    ok = models.BooleanField(default=True)
    error = models.CharField(max_length=300, blank=True)
    request_id = models.CharField(max_length=80, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "kind", "created_at"])]


class PreReviewStatus(models.TextChoices):
    PENDING = "pending", "قيد التحليل"
    DONE = "done", "جاهزة"
    FAILED = "failed", "ما اكتملت"
    SKIPPED = "skipped", "ما تنطبق"


class AIPreReview(BaseModel):
    """Claude reads the PR diff before the human reviewer. Advisory: it never approves anything."""

    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="ai_reviews")
    round = models.PositiveSmallIntegerField()
    pr_url = models.URLField(max_length=200)
    model = models.CharField(max_length=60, blank=True)
    status = models.CharField(max_length=10, choices=PreReviewStatus, default=PreReviewStatus.PENDING)
    summary = models.TextField(blank=True)
    verdict = models.CharField(max_length=20, blank=True)  # ready | needs_changes
    findings = models.JSONField(default=list, blank=True)
    severity_max = models.CharField(max_length=10, blank=True)
    skipped_files = models.JSONField(default=list, blank=True)  # filtered out before sending (secrets)
    error = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["task", "round"], name="ai_review_task_round")]


class AssistantMessage(BaseModel):
    """The tutoring conversation of one programmer on one task."""

    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="assistant_messages")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    role = models.CharField(max_length=10, choices=[("user", "user"), ("assistant", "assistant")])
    body = models.TextField(max_length=20000)

    class Meta:
        ordering = ["created_at"]
