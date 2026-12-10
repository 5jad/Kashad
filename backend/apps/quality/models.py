from django.conf import settings
from django.db import models

from apps.core.models import BaseModel
from apps.execution.models import Review


class AuditReason(models.TextChoices):
    NEW_REVIEWER = "new_reviewer", "مراجع جديد"
    UNDER_WATCH = "under_watch", "تحت تدقيق كامل"
    RANDOM_SAMPLE = "random_sample", "عينة عشوائية"


class ReviewAudit(BaseModel):
    """A sampled approval, checked by an admin (design §8.5)."""

    review = models.OneToOneField(Review, on_delete=models.CASCADE, related_name="audit")
    selected_reason = models.CharField(max_length=15, choices=AuditReason)
    auditor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    agrees = models.BooleanField(null=True)
    notes = models.TextField(max_length=3000, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at"]


class ReviewerStats(BaseModel):
    reviewer = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="review_stats"
    )
    approvals_count = models.PositiveIntegerField(default=0)
    audited_count = models.PositiveIntegerField(default=0)
    audit_agree_rate = models.FloatField(null=True, blank=True)
    disputes_lost = models.PositiveIntegerField(default=0)  # the "warranty misses" of design §5.6
    avg_client_rating = models.FloatField(null=True, blank=True)
    quality_score = models.FloatField(null=True, blank=True)  # 0–100; None until there is data
    audit_rate_override = models.FloatField(null=True, blank=True)  # 1.0 while under watch
    suspended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name_plural = "reviewer stats"


class MetricsSnapshot(BaseModel):
    """Daily copy of /admin/metrics, so trends survive later data changes."""

    day = models.DateField(unique=True)
    data = models.JSONField()

    class Meta:
        ordering = ["-day"]
