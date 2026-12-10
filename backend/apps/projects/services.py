"""Project rules: seats, admin decisions, application validators (design 8.2), ranking (8.1), selection."""

from dataclasses import dataclass
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import User
from apps.catalog.models import Technology
from apps.core.audit import audit
from apps.core.errors import ApiError
from apps.core.money import split_price
from apps.notifications import events
from apps.payments import priority
from apps.profiles.models import Level, ProgrammerProfile, ProgrammerSkill, ProgrammerStatus, SkillSource

from .models import (
    DEFAULT_TRAINING_DISCLAIMER,
    LEVEL_RANK,
    LIVE_APPLICATION,
    AdminReviewNote,
    Application,
    ApplicationStatus,
    Assignment,
    AssignmentStatus,
    Category,
    Mode,
    PricingConfig,
    Project,
    ProjectReviewer,
    ProjectSeat,
    ProjectStatus,
    SeatStatus,
)

REFILL_STATUSES = {ProjectStatus.IN_PROGRESS, ProjectStatus.AT_RISK}
MAX_ACTIVE = {Level.BEGINNER: 1, Level.EXPERIENCED: 2, Level.TRUSTED: 2}
MAX_MEMBER_SEATS = 4
MIN_SEAT_WEIGHT = 5


# ---------- submission ----------


def check_ready_for_review(project: Project) -> None:
    problems = {}
    if len(project.description.strip()) < 100:
        problems["description"] = "الوصف لازم يكون 100 حرف على الأقل حتى المبرمج يفهم الشغل."
    if not project.technologies.exists():
        problems["technologies"] = "اختار تقنية وحدة على الأقل."
    if project.category == Category.PAID and not (project.price_amount and project.currency):
        problems["price_amount"] = "المشروع المدفوع يحتاج سعر وعملة."
    if problems:
        raise ApiError(422, "incomplete_project", "المشروع ناقص قبل الإرسال للمراجعة.", {"fields": problems})


def submit_for_review(project: Project, actor) -> Project:
    check_ready_for_review(project)
    if project.category == Category.TRAINING and not project.disclaimer_text:
        project.disclaimer_text = DEFAULT_TRAINING_DISCLAIMER
    project.submitted_at = timezone.now()
    project.save(update_fields=["submitted_at", "disclaimer_text", "updated_at"])
    project.transition(ProjectStatus.PENDING_REVIEW, actor=actor)
    return project


# ---------- seats ----------


@dataclass
class SeatSpec:
    role_title: str
    weight_percent: int
    is_lead: bool = False
    required_level: str = Level.BEGINNER
    technologies: list[str] | None = None
    description: str = ""


def validate_seats(project: Project, specs: list[SeatSpec]) -> None:
    def bad(message: str):
        raise ApiError(422, "invalid_seats", message)

    if not specs:
        bad("لازم مقعد واحد على الأقل.")
    leads = [s for s in specs if s.is_lead]
    members = [s for s in specs if not s.is_lead]
    if project.mode == Mode.SOLO:
        if len(specs) != 1 or leads:
            bad("المشروع الفردي إله مقعد واحد بدون قائد.")
    else:
        if len(leads) > 1:
            bad("قائد واحد كحد أقصى.")
        if not 1 <= len(members) <= MAX_MEMBER_SEATS or len(specs) < 2:
            bad(f"المشروع التعاوني: من مقعدين لحد {MAX_MEMBER_SEATS} أعضاء + قائد اختياري.")
    if sum(s.weight_percent for s in specs) != 100:
        bad("مجموع أوزان المقاعد لازم يساوي 100.")
    if any(s.weight_percent < MIN_SEAT_WEIGHT for s in specs):
        bad(f"وزن كل مقعد {MIN_SEAT_WEIGHT}% على الأقل.")
    for s in specs:
        if LEVEL_RANK[s.required_level] < LEVEL_RANK[project.required_level]:
            bad("مستوى المقعد ما يكون أقل من مستوى المشروع.")
    if project.category == Category.PAID and project.mode == Mode.TEAM and leads:
        # A paid team needs at least one member below the lead, so juniors get a way in.
        lead_rank = LEVEL_RANK[leads[0].required_level]
        if not any(LEVEL_RANK[m.required_level] < lead_rank for m in members):
            bad("المشروع التعاوني المدفوع يحتاج عضو واحد على الأقل بمستوى أقل من القائد.")


@transaction.atomic
def set_seats(project: Project, specs: list[SeatSpec], actor, request=None) -> list[ProjectSeat]:
    if project.status not in {ProjectStatus.PENDING_REVIEW, ProjectStatus.DRAFT}:
        raise ApiError(409, "seats_locked", "المقاعد تتحدد قبل نشر المشروع فقط.")
    validate_seats(project, specs)
    slugs = {slug for s in specs for slug in (s.technologies or [])}
    techs = {t.slug: t for t in Technology.objects.filter(slug__in=slugs)}
    if unknown := slugs - techs.keys():
        raise ApiError(422, "unknown_technology", "تقنية غير معروفة.", {"unknown": sorted(unknown)})

    amounts = (
        split_price(project.price_amount, [s.weight_percent for s in specs])["seats"]
        if project.category == Category.PAID and project.price_amount
        else [None] * len(specs)
    )
    project.seats.all().delete()
    seats = []
    for i, (spec, amount) in enumerate(zip(specs, amounts, strict=True)):
        seat = ProjectSeat.objects.create(
            project=project,
            position=i,
            role_title=spec.role_title,
            is_lead=spec.is_lead,
            required_level=spec.required_level,
            weight_percent=spec.weight_percent,
            amount=amount,
            description=spec.description,
        )
        seat_techs = [techs[s] for s in spec.technologies or []]
        seat.technologies.set(seat_techs or project.technologies.all())
        seats.append(seat)
    audit("project.seats_set", actor=actor, target=project, data={"count": len(seats)}, request=request)
    return seats


# ---------- admin decision ----------


def price_floor_problem(project: Project) -> str | None:
    if project.category != Category.PAID:
        return None
    config = PricingConfig.current(project.currency)
    if config is None:
        return "الحد الأدنى للأسعار لهالعملة ما محدد بعد بالإعدادات."
    if project.price_amount < config.min_for(project.difficulty):
        return "السعر أقل من الحد الأدنى لهالصعوبة."
    return None


@transaction.atomic
def decide(
    project: Project, *, actor, decision: str, note: str, reviewer: User | None, request=None
) -> Project:
    if project.status != ProjectStatus.PENDING_REVIEW:
        raise ApiError(409, "not_pending", "المشروع مو بانتظار المراجعة.")
    if decision in {AdminReviewNote.Decision.CHANGES_REQUESTED, AdminReviewNote.Decision.REJECTED}:
        if len(note.strip()) < 10:
            raise ApiError(422, "note_required", "اكتب للعميل شنو المطلوب أو سبب الرفض.")
        project.transition(decision, actor=actor, reason=note)
    else:
        if not project.seats.exists():
            raise ApiError(422, "seats_required", "حدد مقاعد المشروع قبل الموافقة.")
        if reviewer is None or not reviewer.is_reviewer or not reviewer.is_active:
            raise ApiError(422, "reviewer_required", "اختار مراجع فعّال للمشروع.")
        from apps.quality.services import can_take_projects

        if not can_take_projects(reviewer):
            raise ApiError(422, "reviewer_suspended", "هذا المراجع تحت تدقيق كامل وما ينسند إله مشروع جديد.")
        if problem := price_floor_problem(project):
            raise ApiError(422, "price_below_floor", problem)
        ProjectReviewer.objects.update_or_create(
            project=project, defaults={"reviewer": reviewer, "assigned_by": actor}
        )
        if project.category == Category.PAID:
            # Deposits arrive with the money phase; until then a paid project waits here.
            project.transition(ProjectStatus.AWAITING_DEPOSIT, actor=actor, reason=note)
        else:
            project.published_at = timezone.now()
            project.save(update_fields=["published_at", "updated_at"])
            project.transition(ProjectStatus.OPEN, actor=actor, reason=note)
    AdminReviewNote.objects.create(project=project, author=actor, decision=decision, note=note)
    audit(
        "project.decision",
        actor=actor,
        target=project,
        data={"decision": decision, "reviewer": str(reviewer.pk) if reviewer else None},
        request=request,
    )
    return project


# ---------- applying ----------


def completed_projects(profile: ProgrammerProfile) -> int:
    return profile.assignments.filter(status=AssignmentStatus.COMPLETED).count()


def active_assignments(profile: ProgrammerProfile) -> int:
    return profile.assignments.filter(status=AssignmentStatus.ACTIVE).count()


def can_apply(profile: ProgrammerProfile, seat: ProjectSeat, *, for_selection: bool = False) -> list[str]:
    """Reasons that block this programmer from this seat. Empty list = allowed."""
    project = seat.project
    errors = []
    # A seat reopened mid-project (design: الاحتياط) takes applications while the work goes on.
    refilling = project.status in REFILL_STATUSES
    if project.status not in {ProjectStatus.OPEN, ProjectStatus.SELECTING} and not refilling:
        errors.append("project_closed")
    if seat.status != SeatStatus.OPEN and not (for_selection and seat.status == SeatStatus.VACANT):
        errors.append("seat_taken")
    if profile.status == ProgrammerStatus.ALUMNI and project.category == Category.PAID:
        errors.append("alumni")
    elif profile.status != ProgrammerStatus.ACTIVE:
        errors.append("inactive_or_waitlisted")
    if profile.cooldown_until and profile.cooldown_until > timezone.now():
        errors.append("cooldown")
    if active_assignments(profile) >= MAX_ACTIVE[profile.level]:
        errors.append("active_limit")
    if LEVEL_RANK[profile.level] < LEVEL_RANK[seat.required_level]:
        errors.append("level_too_low")
    if project.category == Category.PAID:
        if LEVEL_RANK[profile.level] > LEVEL_RANK[seat.required_level]:
            errors.append("level_ceiling")
        if completed_projects(profile) == 0:
            errors.append("needs_one_completed_project")
        if project.priority_fee_paid and priority.last_was_priority(profile):
            errors.append("consecutive_priority")
    if project.mode == Mode.TEAM and not (profile.git_assessment_passed or profile.level != Level.BEGINNER):
        errors.append("git_required")
    if project.assignments.filter(programmer=profile).exclude(status=AssignmentStatus.ACTIVE).exists():
        errors.append("left_before")
    from apps.tracks.services import is_track_only  # tracks depends on projects, not the reverse

    if is_track_only(project, profile):
        errors.append("track_only")
    if not for_selection and priority.in_window(project) and not priority.in_top_share(profile, seat):
        errors.append("priority_window")
    if not for_selection:
        live = project.applications.filter(programmer=profile, status__in=LIVE_APPLICATION)
        if live.exists():
            errors.append("already_applied")
    return errors


REASON_MESSAGES = {
    "project_closed": "المشروع مو مفتوح للتقديم.",
    "seat_taken": "المقعد انشغل.",
    "alumni": "الخريجين ما يقدمون على المشاريع المدفوعة.",
    "inactive_or_waitlisted": "حسابك لازم يكون نشط (اجتياز تقييم التسجيل).",
    "cooldown": "حسابك بفترة انتظار حالياً.",
    "active_limit": "وصلت الحد الأعلى للمشاريع النشطة لمستواك.",
    "level_too_low": "مستواك أقل من المطلوب لهالمقعد.",
    "level_ceiling": "المشاريع المدفوعة لمستواك بالضبط، حتى تبقى فرص للأقل منك.",
    "needs_one_completed_project": "تحتاج تكمل مشروع واحد (تدريبي أو مجاني) قبل المدفوع.",
    "git_required": "المشاريع التعاونية تحتاج اجتياز تقييم Git.",
    "already_applied": "عندك تقديم على هالمشروع.",
    "left_before": "طلعت من هالمشروع قبل؛ ما ترجع إله.",
    "track_only": "هالمشروع ضمن مسار؛ التقديم للمسجلين بالمسار بس.",
    "consecutive_priority": "آخر مشروع إلك كان أولوية؛ ما تاخذ مشروعين أولوية ورا بعض حتى تبقى الفرصة للكل.",
    "priority_window": "هالمشروع بأولوية لأنسب 30% أول 48 ساعة؛ ارجعله بعدين.",
    "priority_newcomer_seat": "مشروع الأولوية التعاوني لازم بيه مقعد لمبرمج عنده مشروع مكتمل واحد أو أقل.",
}


def skill_match(profile: ProgrammerProfile, techs: list[Technology]) -> float:
    if not techs:
        return 0.5
    verified: dict = {}
    declared = set()
    for s in ProgrammerSkill.objects.filter(programmer=profile, technology__in=techs):
        if s.source == SkillSource.SELF:
            declared.add(s.technology_id)
        elif s.score is not None:
            verified[s.technology_id] = max(verified.get(s.technology_id, 0.0), s.score)
    total = 0.0
    for t in techs:
        total += verified.get(t.id, 0.3 if t.id in declared else 0.0)
    return total / len(techs)


def rank(profile: ProgrammerProfile, seat: ProjectSeat) -> tuple[float, dict]:
    """Design 8.1. Newcomers get neutral defaults so a missing history is not a penalty."""
    techs = list(seat.technologies.all()) or list(seat.project.technologies.all())
    skills = skill_match(profile, techs)
    # On-time delivery and reviewer ratings arrive with execution (sprint 3-4); defaults until then.
    reliable = 0.7
    quality = 3.5 / 5
    fairness = {0: 1.0, 1: 0.6}.get(completed_projects(profile), 0.0)
    score = 0.40 * skills + 0.25 * reliable + 0.20 * quality + 0.15 * fairness
    breakdown = {
        "skills": round(skills, 3),
        "reliability": reliable,
        "quality": quality,
        "fairness": fairness,
    }
    return round(score, 4), breakdown


@transaction.atomic
def apply(profile: ProgrammerProfile, seat: ProjectSeat, *, motivation: str, accept_nda: bool, request=None):
    seat = ProjectSeat.objects.select_for_update().select_related("project").get(pk=seat.pk)
    if reasons := can_apply(profile, seat):
        raise ApiError(
            409, "cannot_apply", REASON_MESSAGES.get(reasons[0], "ما تكدر تقدم."), {"reasons": reasons}
        )
    if seat.project.confidential and not accept_nda:
        raise ApiError(422, "nda_required", "المشروع سري: لازم توافق على اتفاقية عدم الإفصاح.")
    score, breakdown = rank(profile, seat)
    try:
        with transaction.atomic():
            app = Application.objects.create(
                project=seat.project,
                seat=seat,
                programmer=profile,
                motivation=motivation,
                ranking_score=score,
                ranking_breakdown=breakdown,
                nda_accepted_at=timezone.now() if accept_nda else None,
            )
    except IntegrityError as err:
        reasons = {"reasons": ["already_applied"]}
        raise ApiError(409, "cannot_apply", REASON_MESSAGES["already_applied"], reasons) from err
    audit("application.create", actor=profile.user, target=app, request=request)
    return app


def withdraw(app: Application, actor, request=None) -> Application:
    if app.status not in {ApplicationStatus.SUBMITTED, ApplicationStatus.SHORTLISTED}:
        raise ApiError(409, "cannot_withdraw", "ما تكدر تسحب هالتقديم بحالته الحالية.")
    app.status = ApplicationStatus.WITHDRAWN
    app.decided_at = timezone.now()
    app.save(update_fields=["status", "decided_at", "updated_at"])
    audit("application.withdraw", actor=actor, target=app, request=request)
    return app


# ---------- reviewer ----------


def can_review(user, project: Project) -> bool:
    if user.is_staff:
        return True
    link = getattr(project, "reviewer_link", None)
    return bool(user.is_reviewer and link and link.reviewer_id == user.pk)


def refresh_ranking(apps: list[Application]) -> None:
    for app in apps:
        if app.status in {ApplicationStatus.SUBMITTED, ApplicationStatus.SHORTLISTED}:
            app.ranking_score, app.ranking_breakdown = rank(app.programmer, app.seat)
            app.save(update_fields=["ranking_score", "ranking_breakdown", "updated_at"])


@transaction.atomic
def reject(app: Application, actor, note: str, request=None) -> Application:
    if app.status not in {ApplicationStatus.SUBMITTED, ApplicationStatus.SHORTLISTED}:
        raise ApiError(409, "not_pending", "التقديم مو بانتظار القرار.")
    app.status, app.decided_at, app.decided_by, app.decision_note = (
        ApplicationStatus.REJECTED,
        timezone.now(),
        actor,
        note,
    )
    app.save()
    audit("application.reject", actor=actor, target=app, request=request)
    events.application_rejected(app)
    return app


CONFLICT_WINDOW_DAYS = 90


def conflict_of_interest(project: Project, programmer: ProgrammerProfile) -> bool:
    """Design §8.5: a reviewer never reviews their own work or a recent teammate's."""
    link = getattr(project, "reviewer_link", None)
    if link is None:
        return False
    reviewer = link.reviewer
    if programmer.user_id == reviewer.pk:
        return True
    reviewer_profile = ProgrammerProfile.objects.filter(user=reviewer).first()
    if reviewer_profile is None:
        return False
    since = timezone.now() - timedelta(days=CONFLICT_WINDOW_DAYS)
    shared = (
        Assignment.objects.filter(programmer=reviewer_profile)
        .filter(Q(left_at__isnull=True) | Q(left_at__gte=since))
        .values("project_id")
    )
    return (
        Assignment.objects.filter(programmer=programmer, project_id__in=shared)
        .filter(Q(left_at__isnull=True) | Q(left_at__gte=since))
        .exists()
    )


BACKUP_NOTES = {"seat_filled", "project_full"}


def is_backup_candidate(app: Application) -> bool:
    """A runner-up turned away only because the seat (or project) filled up."""
    return app.status == ApplicationStatus.REJECTED and app.decision_note in BACKUP_NOTES


@transaction.atomic
def select(app: Application, actor, request=None) -> Assignment:
    seat = ProjectSeat.objects.select_for_update().get(pk=app.seat_id)
    project = Project.objects.select_for_update().get(pk=app.project_id)
    app.refresh_from_db()
    backup = project.status in REFILL_STATUSES
    pending = app.status in {ApplicationStatus.SUBMITTED, ApplicationStatus.SHORTLISTED}
    if not (pending or (backup and is_backup_candidate(app))):
        raise ApiError(409, "not_pending", "التقديم مو بانتظار القرار.")
    if backup and seat.status == SeatStatus.FILLED:
        raise ApiError(409, "seat_taken", "المقعد مشغول.")
    if (
        not pending
        and app.programmer.applications.filter(project=project, status__in=LIVE_APPLICATION).exists()
    ):
        raise ApiError(409, "already_applied", "هالمبرمج عنده تقديم ثاني على المشروع؛ اختار ذاك التقديم.")
    if reasons := can_apply(app.programmer, seat, for_selection=True):
        raise ApiError(
            409, "cannot_select", REASON_MESSAGES.get(reasons[0], "ما ينختار."), {"reasons": reasons}
        )
    if conflict_of_interest(project, app.programmer):
        raise ApiError(
            409,
            "conflict_of_interest",
            "مشرف المشروع ما يكدر يراجع شغل نفسه أو زميل اشتغل وياه خلال آخر 3 أشهر. بدّل المشرف أو المبرمج.",
        )
    if project.priority_fee_paid and project.mode == Mode.TEAM and not backup:
        # Design 8.2: one seat of a priority team project goes to someone with at most one finished project.
        last_seat = not project.seats.exclude(pk=seat.pk).exclude(status=SeatStatus.FILLED).exists()
        team = [a.programmer for a in project.assignments.filter(status=AssignmentStatus.ACTIVE)]
        if last_seat and all(completed_projects(p) > 1 for p in [*team, app.programmer]):
            raise ApiError(
                409,
                "cannot_select",
                REASON_MESSAGES["priority_newcomer_seat"],
                {"reasons": ["priority_newcomer_seat"]},
            )
    now = timezone.now()
    assignment = Assignment.objects.create(
        project=project,
        seat=seat,
        programmer=app.programmer,
        application=app,
        role="lead" if seat.is_lead else "member",
        is_backup=backup,
    )
    app.status, app.decided_at, app.decided_by = ApplicationStatus.ACCEPTED, now, actor
    app.save()
    seat.status = SeatStatus.FILLED
    seat.save(update_fields=["status", "updated_at"])
    # Other applicants for this seat are closed; this programmer leaves no other seat waiting here.
    seat.applications.filter(status__in=["submitted", "shortlisted"]).update(
        status=ApplicationStatus.REJECTED, decided_at=now, decided_by=actor, decision_note="seat_filled"
    )
    if backup:
        audit(
            "assignment.backup", actor=actor, target=assignment, data={"seat": str(seat.pk)}, request=request
        )
        events.backup_joined(assignment)
        from apps.execution.team import sync_repo

        sync_repo(project)
        return assignment
    if project.status == ProjectStatus.OPEN:
        project.transition(ProjectStatus.SELECTING, actor=actor)
    if not project.seats.exclude(status=SeatStatus.FILLED).exists():
        project.applications.filter(status__in=["submitted", "shortlisted"]).update(
            status=ApplicationStatus.REJECTED, decided_at=now, decided_by=actor, decision_note="project_full"
        )
        project.transition(ProjectStatus.IN_PROGRESS, actor=actor)
    audit("application.select", actor=actor, target=app, data={"seat": str(seat.pk)}, request=request)
    events.application_accepted(app)
    return assignment
