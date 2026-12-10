import secrets

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.models import BaseModel
from apps.profiles.models import ProgrammerProfile
from apps.projects.models import Project


class RatingDirection(models.TextChoices):
    CLIENT_TO_PROGRAMMER = "client_to_programmer", "العميل ← المبرمج"
    PROGRAMMER_TO_CLIENT = "programmer_to_client", "المبرمج ← العميل"


class Rating(BaseModel):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="ratings")
    rater = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    ratee = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="ratings_received"
    )
    direction = models.CharField(max_length=25, choices=RatingDirection)
    quality = models.PositiveSmallIntegerField()
    timeliness = models.PositiveSmallIntegerField()
    comment = models.TextField(max_length=2000, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["project", "rater", "ratee", "direction"], name="rating_once"),
            models.CheckConstraint(
                name="rating_range",
                condition=Q(quality__gte=1, quality__lte=5, timeliness__gte=1, timeliness__lte=5),
            ),
        ]


class PointsKind(models.TextChoices):
    PROJECT = "project", "إكمال مشروع"
    REVIEW = "review", "مراجعة"
    REVIEW_PENALTY = "review_penalty", "خصم مراجعة"
    WITHDRAWAL_PENALTY = "withdrawal_penalty", "انسحاب"
    DISAPPEARANCE_PENALTY = "disappearance_penalty", "اختفاء"
    REDEMPTION = "redemption", "صرف"
    MANUAL = "manual", "تعديل إداري"


class PointsEntry(BaseModel):
    """Append-only ledger. ProgrammerProfile.total_points is the sum of these rows."""

    programmer = models.ForeignKey(ProgrammerProfile, on_delete=models.CASCADE, related_name="points_entries")
    kind = models.CharField(max_length=25, choices=PointsKind)
    points = models.IntegerField()
    project = models.ForeignKey(Project, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    breakdown = models.JSONField(default=dict, blank=True)
    note = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            # Points for finishing a project are awarded once per programmer per project.
            models.UniqueConstraint(
                fields=["programmer", "project"], condition=Q(kind="project"), name="project_points_once"
            ),
        ]


class LevelChange(BaseModel):
    programmer = models.ForeignKey(ProgrammerProfile, on_delete=models.CASCADE, related_name="level_changes")
    from_level = models.CharField(max_length=20)
    to_level = models.CharField(max_length=20)
    reason = models.JSONField(default=dict)

    class Meta:
        ordering = ["-created_at"]


def new_verification_code() -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O or 1/I confusion
    raw = "".join(secrets.choice(alphabet) for _ in range(8))
    return f"KSH-{raw[:4]}-{raw[4:]}"


class Certificate(BaseModel):
    class Kind(models.TextChoices):
        FULL = "full", "كاملة"
        PARTIAL = "partial", "جزئية"

    programmer = models.ForeignKey(ProgrammerProfile, on_delete=models.PROTECT, related_name="certificates")
    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name="certificates")
    kind = models.CharField(max_length=10, choices=Kind, default=Kind.FULL)
    verification_code = models.CharField(max_length=20, unique=True, default=new_verification_code)
    # Snapshots, so the certificate never changes after issue.
    programmer_name = models.CharField(max_length=150)
    public_title = models.CharField(max_length=200)
    role_title = models.CharField(max_length=80)
    category = models.CharField(max_length=10)
    difficulty = models.CharField(max_length=15)
    technologies = models.JSONField(default=list)
    reviewer_name = models.CharField(max_length=150, blank=True)
    reviewer_rating = models.PositiveSmallIntegerField(null=True, blank=True)
    points = models.IntegerField(default=0)
    completed_on = models.DateField()
    issued_at = models.DateTimeField(auto_now_add=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_reason = models.TextField(max_length=1000, blank=True)

    class Meta:
        ordering = ["-issued_at"]
        constraints = [
            models.UniqueConstraint(fields=["programmer", "project"], name="certificate_once"),
        ]
