from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.models import BaseModel
from apps.projects.models import Project


class ReasonKind(models.TextChoices):
    DELAY = "delay", "تأخير"
    QUALITY = "quality", "جودة الشغل"
    REJECTION = "rejection", "رفض التسليم"
    REVIEWER_CONFLICT = "reviewer_conflict", "خلاف ويا المشرف"
    PAYMENT = "payment", "الدفع"
    OTHER = "other", "غير ذلك"


class DisputeStatus(models.TextChoices):
    OPEN = "open", "مفتوح"
    UNDER_REVIEW = "under_review", "قيد النظر"
    RESOLVED = "resolved", "محسوم"


class Outcome(models.TextChoices):
    CONTINUE_WORK = "continue_work", "يرجع للتنفيذ"
    ACCEPT_DELIVERY = "accept_delivery", "التسليم مقبول"
    BACK_TO_WARRANTY = "back_to_warranty", "يرجع لفترة الضمان"
    CANCEL_PROJECT = "cancel_project", "إلغاء المشروع"


class Against(models.TextChoices):
    PROGRAMMERS = "programmers", "الفريق"
    CLIENT = "client", "العميل"
    REVIEWER = "reviewer", "المشرف"
    NONE = "none", "ما أحد"


class Dispute(BaseModel):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="disputes")
    opened_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    reason_kind = models.CharField(max_length=20, choices=ReasonKind)
    description = models.TextField(max_length=5000)
    # The project's supervisor judges, unless the dispute is about them: then admins (arbiter = None).
    arbiter = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    status = models.CharField(max_length=15, choices=DisputeStatus, default=DisputeStatus.OPEN)
    project_status_before = models.CharField(max_length=20)
    outcome = models.CharField(max_length=20, choices=Outcome, blank=True)
    against = models.CharField(max_length=15, choices=Against, blank=True)
    decision = models.TextField(max_length=5000, blank=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["project"], condition=~Q(status="resolved"), name="one_live_dispute_per_project"
            ),
        ]


class DisputeMessage(BaseModel):
    dispute = models.ForeignKey(Dispute, on_delete=models.CASCADE, related_name="messages")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    body = models.TextField(max_length=4000)

    class Meta:
        ordering = ["created_at"]
