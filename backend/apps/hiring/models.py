from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.models import BaseModel
from apps.core.money import Currency
from apps.core.state_machine import StateMachineMixin
from apps.organizations.models import Organization
from apps.profiles.models import Level, ProgrammerProfile
from apps.projects.models import Project
from apps.tracks.models import Track


class ViewContext(models.TextChoices):
    TRACK = "track", "مسار"
    SEARCH = "search", "بحث"
    DIRECT = "direct", "مباشر"


class CandidateView(BaseModel):
    """Every time a company is shown a candidate, anonymised or not."""

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="+")
    programmer = models.ForeignKey(ProgrammerProfile, on_delete=models.CASCADE, related_name="+")
    viewer = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    context = models.CharField(max_length=10, choices=ViewContext)
    anonymized = models.BooleanField(default=True)


class EngagementKind(models.TextChoices):
    INTERVIEW = "interview", "مقابلة"
    PAID_PROJECT = "paid_project", "مشروع مدفوع"
    JOB_OFFER = "job_offer", "عرض وظيفة"


class EngagementStatus(models.TextChoices):
    SENT = "sent", "مُرسل"
    ACCEPTED = "accepted", "مقبول"
    DECLINED = "declined", "مرفوض"
    EXPIRED = "expired", "منتهي"
    WITHDRAWN = "withdrawn", "مسحوب"


class EngagementRequest(StateMachineMixin, BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="engagements")
    programmer = models.ForeignKey(ProgrammerProfile, on_delete=models.PROTECT, related_name="engagements")
    sent_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    kind = models.CharField(max_length=15, choices=EngagementKind)
    project = models.ForeignKey(Project, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    track = models.ForeignKey(Track, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    message = models.TextField(max_length=3000)
    status = models.CharField(
        max_length=10, choices=EngagementStatus, default=EngagementStatus.SENT, db_index=True
    )
    expires_at = models.DateTimeField()
    responded_at = models.DateTimeField(null=True, blank=True)
    response_note = models.CharField(max_length=1000, blank=True)

    TRANSITIONS = {
        "sent": {"accepted", "declined", "expired", "withdrawn"},
    }

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            # One open request per company and programmer at a time.
            models.UniqueConstraint(
                fields=["organization", "programmer"], condition=Q(status="sent"), name="one_open_engagement"
            ),
        ]


class HireSource(models.TextChoices):
    TRACK = "track", "مسار"
    PROJECT = "project", "مشروع"
    DIRECT = "direct", "مباشر"
    SELF_REPORTED = "self_reported", "بلّغ عنه المبرمج"


class HireStatus(models.TextChoices):
    REPORTED = "reported", "مبلّغ عنه"
    CONFIRMED = "confirmed", "مؤكد"
    FEE_DUE = "fee_due", "الرسم مستحق"
    FEE_PAID = "fee_paid", "الرسم مدفوع"
    REPLACEMENT_REQUESTED = "replacement_requested", "طلب بديل"
    REPLACED = "replaced", "تم التبديل"
    WAIVED = "waived", "معفى"
    DISPUTED = "disputed", "متنازع عليه"


class Hire(StateMachineMixin, BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="hires")
    programmer = models.ForeignKey(ProgrammerProfile, on_delete=models.PROTECT, related_name="hires")
    reported_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    source = models.CharField(max_length=15, choices=HireSource)
    track = models.ForeignKey(Track, null=True, blank=True, on_delete=models.SET_NULL, related_name="hires")
    engagement = models.OneToOneField(
        EngagementRequest, null=True, blank=True, on_delete=models.SET_NULL, related_name="hire"
    )
    role_title = models.CharField(max_length=120)
    level_at_hire = models.CharField(max_length=20, choices=Level)
    start_date = models.DateField()
    status = models.CharField(max_length=24, choices=HireStatus, default=HireStatus.REPORTED, db_index=True)
    # Fee (design 8.7). Money is integer minor units; payment itself arrives with the money sprint.
    currency = models.CharField(max_length=3, choices=Currency, blank=True)
    base_fee = models.BigIntegerField(null=True, blank=True)
    discount_percent = models.PositiveSmallIntegerField(default=0)
    fee_amount = models.BigIntegerField(null=True, blank=True)
    fee_breakdown = models.JSONField(default=dict, blank=True)
    fee_due_at = models.DateField(null=True, blank=True)
    guarantee_ends_at = models.DateField(null=True, blank=True)
    fee_reminded_at = models.DateTimeField(null=True, blank=True)
    replacement_reason = models.TextField(max_length=3000, blank=True)
    admin_note = models.CharField(max_length=1000, blank=True)

    TRANSITIONS = {
        "reported": {"confirmed", "disputed"},
        "confirmed": {"fee_due"},
        "fee_due": {"fee_paid", "waived", "replacement_requested", "disputed"},
        "fee_paid": {"replacement_requested"},
        "replacement_requested": {"replaced", "fee_due", "fee_paid", "waived"},
        "disputed": {"confirmed", "waived"},
    }

    class Meta:
        ordering = ["-created_at"]
