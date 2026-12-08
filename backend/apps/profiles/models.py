import secrets
import string

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models

from apps.catalog.models import Technology
from apps.core.models import BaseModel
from apps.core.state_machine import StateMachineMixin


class Level(models.TextChoices):
    BEGINNER = "beginner", "مبتدئ"
    EXPERIENCED = "experienced", "متمرس"
    TRUSTED = "trusted", "موثوق"


class ProgrammerStatus(models.TextChoices):
    ASSESSMENT_PENDING = "assessment_pending", "بانتظار التقييم"
    ACTIVE = "active", "نشط"
    WAITLISTED = "waitlisted", "قائمة انتظار"
    SUSPENDED = "suspended", "معلّق"
    ALUMNI = "alumni", "خريج"


SLUG_PATTERN = r"^[a-z0-9](?:[a-z0-9-]{1,28}[a-z0-9])$"
slug_validator = RegexValidator(
    SLUG_PATTERN, "الرابط: 3–30 حرف إنكليزي صغير أو رقم أو شرطة، وما يبدي أو ينتهي بشرطة."
)
RESERVED_SLUGS = {"admin", "api", "me", "new", "edit", "settings", "kashad", "support", "help"}


def random_public_slug() -> str:
    # Not derived from name or email: the public link must not leak personal data.
    alphabet = string.ascii_lowercase + string.digits
    return "p-" + "".join(secrets.choice(alphabet) for _ in range(8))


class ProgrammerProfile(StateMachineMixin, BaseModel):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="programmer_profile"
    )
    public_slug = models.CharField(
        max_length=30, unique=True, default=random_public_slug, validators=[slug_validator]
    )
    is_public = models.BooleanField(default=True)
    bio = models.TextField(max_length=1000, blank=True)
    university = models.CharField(max_length=150, blank=True)
    graduation_year = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1980), MaxValueValidator(2040)]
    )
    github_username = models.CharField(
        max_length=39,
        blank=True,
        validators=[
            RegexValidator(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$", "اسم GitHub غير صحيح.")
        ],
    )

    level = models.CharField(max_length=20, choices=Level, default=Level.BEGINNER)
    status = models.CharField(
        max_length=24, choices=ProgrammerStatus, default=ProgrammerStatus.ASSESSMENT_PENDING
    )
    total_points = models.IntegerField(default=0)
    git_assessment_passed = models.BooleanField(default=False)
    cooldown_until = models.DateTimeField(null=True, blank=True)
    graduated_at = models.DateTimeField(null=True, blank=True)

    TRANSITIONS = {
        "assessment_pending": {"active", "suspended"},
        "active": {"waitlisted", "suspended", "alumni"},
        "waitlisted": {"active", "suspended"},
        "suspended": {"active", "assessment_pending"},
        "alumni": set(),
    }

    def __str__(self) -> str:
        return f"{self.user.full_name} ({self.public_slug})"


class SkillSource(models.TextChoices):
    SELF = "self", "إقرار شخصي"
    ASSESSMENT = "assessment", "التقييم"
    PROJECT = "project", "مشروع"
    TRACK = "track", "مسار"


class ProgrammerSkill(BaseModel):
    programmer = models.ForeignKey(ProgrammerProfile, on_delete=models.CASCADE, related_name="skills")
    technology = models.ForeignKey(Technology, on_delete=models.PROTECT, related_name="+")
    source = models.CharField(max_length=20, choices=SkillSource)
    score = models.FloatField(
        null=True, blank=True, validators=[MinValueValidator(0.0), MaxValueValidator(1.0)]
    )  # null for self-declared skills

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["programmer", "technology", "source"], name="skill_unique_source")
        ]

    def __str__(self) -> str:
        return f"{self.technology} ({self.source})"
