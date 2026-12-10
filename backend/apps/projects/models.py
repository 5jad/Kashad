from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.catalog.models import Technology
from apps.core.models import BaseModel
from apps.core.money import Currency
from apps.core.state_machine import StateMachineMixin
from apps.organizations.models import Organization
from apps.profiles.models import Level, ProgrammerProfile

DEFAULT_TRAINING_DISCLAIMER = (
    "هذا مشروع تدريبي للتعلم واكتساب الخبرة. ما يُستخدم تجارياً، وما يُدفع عليه أجر، "
    "والكود يبقى للمبرمج يعرضه ضمن أعماله."
)


class Category(models.TextChoices):
    TRAINING = "training", "تدريبي"
    FREE = "free", "مجاني"
    PAID = "paid", "مدفوع"


class Origin(models.TextChoices):
    CLIENT = "client", "عميل"
    PLATFORM = "platform", "المنصة"


class Difficulty(models.TextChoices):
    BEGINNER = "beginner", "مبتدئ"
    INTERMEDIATE = "intermediate", "متوسط"


class Mode(models.TextChoices):
    SOLO = "solo", "فردي"
    TEAM = "team", "تعاوني"


class ProjectStatus(models.TextChoices):
    DRAFT = "draft", "مسودة"
    PENDING_REVIEW = "pending_review", "بانتظار مراجعة الإدارة"
    CHANGES_REQUESTED = "changes_requested", "يحتاج تعديل"
    REJECTED = "rejected", "مرفوض"
    AWAITING_DEPOSIT = "awaiting_deposit", "بانتظار الإيداع"
    OPEN = "open", "مفتوح للتقديم"
    SELECTING = "selecting", "جاري الاختيار"
    IN_PROGRESS = "in_progress", "قيد التنفيذ"
    AT_RISK = "at_risk", "متأخر"
    FINAL_REVIEW = "final_review", "المراجعة النهائية"
    DELIVERED = "delivered", "مُسلّم"
    RATED = "rated", "مُقيّم"
    WARRANTY = "warranty", "فترة الضمان"
    CLOSED = "closed", "مغلق"
    DISPUTED = "disputed", "نزاع"
    CANCELLED = "cancelled", "ملغي"


# Statuses anyone can see on the public board / detail page.
PUBLIC_STATUSES = {ProjectStatus.OPEN, ProjectStatus.SELECTING, ProjectStatus.IN_PROGRESS}
EDITABLE_STATUSES = {ProjectStatus.DRAFT, ProjectStatus.CHANGES_REQUESTED}

LEVEL_RANK = {Level.BEGINNER: 0, Level.EXPERIENCED: 1, Level.TRUSTED: 2}


class PricingConfig(BaseModel):
    """Admin-set prices per currency (smallest unit). A new row with a later effective_from replaces the
    old one from that moment; old rows stay for history and for anything priced under them."""

    currency = models.CharField(max_length=3, choices=Currency)
    effective_from = models.DateTimeField(default=timezone.now, db_index=True)
    min_price_beginner = models.BigIntegerField()
    min_price_intermediate = models.BigIntegerField()
    # Base fee for one hire of a beginner (design 8.7). Empty = not priced yet: hires wait for it.
    hiring_fee_base = models.BigIntegerField(null=True, blank=True)
    # Paid by a client for a 48-hour window reserved to the best-matched programmers. Empty = not offered.
    priority_fee = models.BigIntegerField(null=True, blank=True)

    class Meta:
        ordering = ["currency", "-effective_from"]
        constraints = [
            models.UniqueConstraint(
                fields=["currency", "effective_from"], name="pricing_currency_from_unique"
            )
        ]

    @classmethod
    def current(cls, currency: str, at=None) -> "PricingConfig | None":
        at = at or timezone.now()
        return (
            cls.objects.filter(currency=currency, effective_from__lte=at).order_by("-effective_from").first()
        )

    def min_for(self, difficulty: str) -> int:
        if difficulty == Difficulty.INTERMEDIATE:
            return self.min_price_intermediate
        return self.min_price_beginner

    def __str__(self) -> str:
        return f"{self.currency} from {self.effective_from:%Y-%m-%d}"


class Project(StateMachineMixin, BaseModel):
    category = models.CharField(max_length=10, choices=Category)
    origin = models.CharField(max_length=10, choices=Origin, default=Origin.CLIENT)
    organization = models.ForeignKey(
        Organization, null=True, blank=True, on_delete=models.PROTECT, related_name="projects"
    )
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    title = models.CharField(max_length=150)
    summary = models.CharField(max_length=300)
    description = models.TextField(max_length=10000)
    requirements = models.TextField(max_length=5000, blank=True)
    technologies = models.ManyToManyField(Technology, related_name="projects")
    difficulty = models.CharField(max_length=15, choices=Difficulty, default=Difficulty.BEGINNER)
    required_level = models.CharField(max_length=20, choices=Level, default=Level.BEGINNER)
    mode = models.CharField(max_length=10, choices=Mode, default=Mode.SOLO)
    expected_duration_days = models.PositiveSmallIntegerField()
    price_amount = models.BigIntegerField(null=True, blank=True)
    currency = models.CharField(max_length=3, choices=Currency, blank=True)
    # Priority (design 5.4, 8.2): the client pays a fee for a 48h window reserved to the top 30%.
    priority_requested = models.BooleanField(default=False)
    priority_fee_amount = models.BigIntegerField(null=True, blank=True)  # fixed when requested
    priority_fee_paid = models.BooleanField(default=False)
    priority_queued_at = models.DateTimeField(
        null=True, blank=True
    )  # paid, waiting for room under the 30% cap
    priority_window_ends_at = models.DateTimeField(null=True, blank=True)
    confidential = models.BooleanField(default=False)
    disclaimer_text = models.TextField(blank=True)
    github_repo = models.CharField(max_length=140, blank=True)  # "owner/name"
    status = models.CharField(
        max_length=20, choices=ProjectStatus, default=ProjectStatus.DRAFT, db_index=True
    )
    submitted_at = models.DateTimeField(null=True, blank=True)
    published_at = models.DateTimeField(null=True, blank=True, db_index=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    warranty_ends_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    ownership_transferred_at = models.DateTimeField(null=True, blank=True)

    TRANSITIONS = {
        "draft": {"pending_review"},
        "pending_review": {"changes_requested", "rejected", "awaiting_deposit", "open"},
        "changes_requested": {"pending_review"},
        "awaiting_deposit": {"open", "cancelled"},
        "open": {"selecting", "cancelled"},
        "selecting": {"in_progress", "open", "cancelled"},
        "in_progress": {"final_review", "at_risk", "disputed", "cancelled"},
        "at_risk": {"in_progress", "disputed", "cancelled"},
        "final_review": {"in_progress", "delivered", "disputed"},
        "delivered": {"rated", "disputed"},
        "rated": {"warranty"},
        "warranty": {"closed", "disputed"},
        "disputed": {"in_progress", "delivered", "warranty", "cancelled"},
    }

    class Meta:
        ordering = ["-published_at", "-created_at"]
        constraints = [
            models.CheckConstraint(
                name="paid_project_has_price",
                condition=~Q(category="paid") | (Q(price_amount__gt=0) & ~Q(currency="")),
            ),
        ]

    def __str__(self) -> str:
        return self.title


class AdminReviewNote(BaseModel):
    class Decision(models.TextChoices):
        APPROVED = "approved", "موافقة"
        CHANGES_REQUESTED = "changes_requested", "يحتاج تعديل"
        REJECTED = "rejected", "رفض"

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="review_notes")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    decision = models.CharField(max_length=20, choices=Decision)
    note = models.TextField(max_length=3000, blank=True)

    class Meta:
        ordering = ["-created_at"]


class SeatStatus(models.TextChoices):
    OPEN = "open", "مفتوح"
    FILLED = "filled", "مشغول"
    VACANT = "vacant", "شاغر"


class ProjectSeat(BaseModel):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="seats")
    position = models.PositiveSmallIntegerField(default=0)
    role_title = models.CharField(max_length=80)
    is_lead = models.BooleanField(default=False)
    technologies = models.ManyToManyField(Technology, blank=True, related_name="+")
    required_level = models.CharField(max_length=20, choices=Level, default=Level.BEGINNER)
    weight_percent = models.PositiveSmallIntegerField()
    amount = models.BigIntegerField(null=True, blank=True)
    description = models.TextField(max_length=3000, blank=True)
    status = models.CharField(max_length=10, choices=SeatStatus, default=SeatStatus.OPEN)

    class Meta:
        ordering = ["position", "created_at"]

    def __str__(self) -> str:
        return f"{self.project} / {self.role_title}"


class ApplicationStatus(models.TextChoices):
    SUBMITTED = "submitted", "مُقدّم"
    SHORTLISTED = "shortlisted", "قائمة مختصرة"
    ACCEPTED = "accepted", "مقبول"
    REJECTED = "rejected", "ما انقبل"
    WITHDRAWN = "withdrawn", "مسحوب"


LIVE_APPLICATION = [ApplicationStatus.SUBMITTED, ApplicationStatus.SHORTLISTED, ApplicationStatus.ACCEPTED]


class Application(BaseModel):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="applications")
    seat = models.ForeignKey(ProjectSeat, on_delete=models.CASCADE, related_name="applications")
    programmer = models.ForeignKey(ProgrammerProfile, on_delete=models.CASCADE, related_name="applications")
    motivation = models.TextField(max_length=2000, blank=True)
    status = models.CharField(max_length=12, choices=ApplicationStatus, default=ApplicationStatus.SUBMITTED)
    ranking_score = models.FloatField(null=True, blank=True)
    ranking_breakdown = models.JSONField(default=dict, blank=True)
    nda_accepted_at = models.DateTimeField(null=True, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    decision_note = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            # One live application per programmer per project (whatever the seat).
            models.UniqueConstraint(
                fields=["project", "programmer"],
                condition=Q(status__in=["submitted", "shortlisted", "accepted"]),
                name="one_live_application_per_project",
            ),
        ]


class AssignmentStatus(models.TextChoices):
    ACTIVE = "active", "نشط"
    COMPLETED = "completed", "مكتمل"
    WITHDRAWN = "withdrawn", "منسحب"
    REPLACED = "replaced", "مُستبدل"


class LeaveReason(models.TextChoices):
    WITHDREW = "withdrew", "انسحب"
    EXCUSED = "excused", "انسحاب بعذر"
    INACTIVE = "inactive", "انقطع عن الشغل"
    REMOVED = "removed", "أُبعد بقرار"


class Assignment(BaseModel):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="assignments")
    seat = models.ForeignKey(ProjectSeat, on_delete=models.CASCADE, related_name="assignments")
    programmer = models.ForeignKey(ProgrammerProfile, on_delete=models.PROTECT, related_name="assignments")
    application = models.OneToOneField(
        Application, null=True, blank=True, on_delete=models.SET_NULL, related_name="assignment"
    )
    role = models.CharField(max_length=10, choices=[("member", "عضو"), ("lead", "قائد")], default="member")
    status = models.CharField(max_length=10, choices=AssignmentStatus, default=AssignmentStatus.ACTIVE)
    is_backup = models.BooleanField(default=False)  # joined mid-project to fill a vacant seat
    joined_at = models.DateTimeField(auto_now_add=True)
    left_at = models.DateTimeField(null=True, blank=True)
    leave_reason = models.CharField(max_length=12, choices=LeaveReason, blank=True)
    leave_note = models.CharField(max_length=1000, blank=True)
    # Paid projects: share actually paid / share before quality deductions, set when the project closes.
    quality_factor = models.FloatField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["seat"], condition=Q(status="active"), name="one_active_assignment_per_seat"
            ),
        ]


class ProjectReviewer(BaseModel):
    project = models.OneToOneField(Project, on_delete=models.CASCADE, related_name="reviewer_link")
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="reviewed_projects"
    )
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
