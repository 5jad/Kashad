from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from apps.catalog.models import Technology
from apps.core.models import BaseModel
from apps.core.state_machine import StateMachineMixin
from apps.organizations.models import Organization
from apps.profiles.models import Level, ProgrammerProfile
from apps.projects.models import Project


class SkillRequestStatus(models.TextChoices):
    SUBMITTED = "submitted", "مُرسل"
    APPROVED = "approved", "مقبول، بانتظار مسار"
    MERGED = "merged", "داخل بمسار"
    REJECTED = "rejected", "مرفوض"
    FULFILLED = "fulfilled", "تحقق"
    CLOSED = "closed", "مغلق"


class SkillRequest(StateMachineMixin, BaseModel):
    """A company asks for people with certain skills. The platform answers with a track."""

    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="skill_requests")
    technologies = models.ManyToManyField(Technology, related_name="+")
    role_title = models.CharField(max_length=120)
    target_level = models.CharField(max_length=20, choices=Level, default=Level.BEGINNER)
    expected_hires = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(50)]
    )
    timeframe_weeks = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(2), MaxValueValidator(52)]
    )
    scenarios = models.TextField(max_length=5000, blank=True)
    contact_person = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    status = models.CharField(
        max_length=12, choices=SkillRequestStatus, default=SkillRequestStatus.SUBMITTED, db_index=True
    )
    admin_note = models.CharField(max_length=1000, blank=True)
    track = models.ForeignKey(
        "Track", null=True, blank=True, on_delete=models.SET_NULL, related_name="skill_requests"
    )

    TRANSITIONS = {
        "submitted": {"approved", "rejected", "closed"},
        "approved": {"merged", "closed"},
        "merged": {"fulfilled", "closed"},
        "fulfilled": {"closed"},
    }

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.role_title} — {self.organization}"


class TrackStatus(models.TextChoices):
    DESIGNING = "designing", "قيد التصميم"
    ENROLLING = "enrolling", "التسجيل مفتوح"
    RUNNING = "running", "شغّال"
    COMPLETED = "completed", "مكتمل"
    ARCHIVED = "archived", "مؤرشف"


class Track(StateMachineMixin, BaseModel):
    """A sequence of projects that prepares programmers for what one or more companies asked for."""

    title = models.CharField(max_length=150)
    description = models.TextField(max_length=5000)
    technologies = models.ManyToManyField(Technology, related_name="tracks")
    target_level = models.CharField(max_length=20, choices=Level, default=Level.BEGINNER)
    seats = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    status = models.CharField(
        max_length=12, choices=TrackStatus, default=TrackStatus.DESIGNING, db_index=True
    )
    completed_at = models.DateTimeField(null=True, blank=True)
    # The companies that asked for the track see its graduates first, until this date.
    first_look_until = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    TRANSITIONS = {
        "designing": {"enrolling", "archived"},
        "enrolling": {"running", "designing", "archived"},
        "running": {"completed", "enrolling"},
        "completed": {"archived"},
    }

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return self.title


class TrackProject(BaseModel):
    track = models.ForeignKey(Track, on_delete=models.CASCADE, related_name="track_projects")
    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name="track_links")
    order = models.PositiveSmallIntegerField(default=1)

    class Meta:
        ordering = ["order", "created_at"]
        constraints = [models.UniqueConstraint(fields=["track", "project"], name="track_project_once")]


class EnrollmentStatus(models.TextChoices):
    ENROLLED = "enrolled", "مسجّل"
    WAITLISTED = "waitlisted", "قائمة انتظار"
    COMPLETED = "completed", "أكمل المسار"
    DROPPED = "dropped", "انسحب"


class TrackEnrollment(BaseModel):
    track = models.ForeignKey(Track, on_delete=models.CASCADE, related_name="enrollments")
    programmer = models.ForeignKey(
        ProgrammerProfile, on_delete=models.CASCADE, related_name="track_enrollments"
    )
    status = models.CharField(max_length=12, choices=EnrollmentStatus, default=EnrollmentStatus.ENROLLED)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at"]
        constraints = [models.UniqueConstraint(fields=["track", "programmer"], name="enroll_once")]
