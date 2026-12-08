from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from apps.catalog.models import Technology
from apps.core.models import BaseModel
from apps.core.state_machine import StateMachineMixin
from apps.profiles.models import ProgrammerProfile


class AssessmentKind(models.TextChoices):
    ENTRY = "entry", "تقييم التسجيل"
    GIT = "git", "تقييم Git"


class AssessmentTask(BaseModel):
    """A challenge written by the administration. One is drawn at random when an attempt starts."""

    kind = models.CharField(max_length=10, choices=AssessmentKind)
    title = models.CharField(max_length=200)
    instructions = models.TextField(help_text="Markdown. Shown to the programmer only after starting.")
    time_limit_minutes = models.PositiveSmallIntegerField(
        default=60, validators=[MinValueValidator(10), MaxValueValidator(180)]
    )
    technologies = models.ManyToManyField(Technology, blank=True, related_name="+")
    grading_notes = models.TextField(blank=True, help_text="For reviewers only.")
    is_active = models.BooleanField(default=True)

    def __str__(self) -> str:
        return f"[{self.kind}] {self.title}"


class AttemptStatus(models.TextChoices):
    IN_PROGRESS = "in_progress", "جاري"
    SUBMITTED = "submitted", "بانتظار التصحيح"
    GRADED = "graded", "مُصحّح"
    EXPIRED = "expired", "انتهى الوقت"


class Assessment(StateMachineMixin, BaseModel):
    programmer = models.ForeignKey(ProgrammerProfile, on_delete=models.CASCADE, related_name="assessments")
    kind = models.CharField(max_length=10, choices=AssessmentKind)
    task = models.ForeignKey(AssessmentTask, on_delete=models.PROTECT, related_name="attempts")
    status = models.CharField(max_length=20, choices=AttemptStatus, default=AttemptStatus.IN_PROGRESS)
    started_at = models.DateTimeField()
    deadline_at = models.DateTimeField()
    submitted_at = models.DateTimeField(null=True, blank=True)
    answer_text = models.TextField(max_length=20000, blank=True)
    repo_url = models.URLField(blank=True)

    score = models.PositiveSmallIntegerField(null=True, blank=True, validators=[MaxValueValidator(100)])
    passed = models.BooleanField(null=True, blank=True)
    feedback = models.TextField(blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    graded_at = models.DateTimeField(null=True, blank=True)

    TRANSITIONS = {
        "in_progress": {"submitted", "expired"},
        "submitted": {"graded"},
        "graded": set(),
        "expired": set(),
    }

    class Meta:
        ordering = ["-started_at"]
        constraints = [
            # At most one open attempt per programmer and kind.
            models.UniqueConstraint(
                fields=["programmer", "kind"],
                condition=models.Q(status="in_progress"),
                name="one_open_attempt_per_kind",
            )
        ]

    def __str__(self) -> str:
        return f"{self.programmer} · {self.kind} · {self.status}"


class AssessmentSkillScore(BaseModel):
    assessment = models.ForeignKey(Assessment, on_delete=models.CASCADE, related_name="skill_scores")
    technology = models.ForeignKey(Technology, on_delete=models.PROTECT, related_name="+")
    score = models.FloatField(validators=[MinValueValidator(0.0), MaxValueValidator(1.0)])

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["assessment", "technology"], name="assessment_skill_unique")
        ]
