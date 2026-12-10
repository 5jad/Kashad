"""Closing a project: client acceptance, warranty, points (design 8.3), levels (8.4) and certificates."""

from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Avg, Sum
from django.utils import timezone

from apps.core.audit import audit
from apps.core.errors import ApiError
from apps.disputes.services import disputes_lost_by
from apps.execution.models import Review, ReviewTarget, Task, TaskStatus
from apps.profiles.models import Level, ProgrammerProfile
from apps.projects.models import Assignment, AssignmentStatus, Category, Mode, Origin, Project, ProjectStatus

from .models import Certificate, LevelChange, PointsEntry, PointsKind, Rating, RatingDirection

BASE_POINTS = {"beginner": 100, "intermediate": 200}
TEAM_BONUS = 1.10
FIRST_PASS_BONUS = 1.20

LEVEL_RULES = {
    Level.EXPERIENCED: {"points": 300, "projects": 2, "avg": 3.5},
    Level.TRUSTED: {"points": 1000, "projects": 5, "team_projects": 1, "avg": 4.0, "disputes_lost": 0},
}
AT_MOST = {"disputes_lost"}  # requirements that are a ceiling, not a floor
NEXT_LEVEL = {Level.BEGINNER: Level.EXPERIENCED, Level.EXPERIENCED: Level.TRUSTED}


def _days(name: str, default: int) -> int:
    return int(getattr(settings, name, default))


# ---------- acceptance & warranty ----------


def _team(project: Project) -> list[Assignment]:
    return list(
        project.assignments.select_related("programmer__user", "seat").filter(status=AssignmentStatus.ACTIVE)
    )


def _start_warranty(project: Project, actor, reason: str) -> None:
    project.transition(ProjectStatus.RATED, actor=actor, reason=reason)
    project.warranty_ends_at = timezone.now() + timedelta(days=_days("WARRANTY_DAYS", 14))
    project.save(update_fields=["warranty_ends_at", "updated_at"])
    project.transition(ProjectStatus.WARRANTY, actor=actor)


@transaction.atomic
def accept(project: Project, client_user, *, quality: int, timeliness: int, comment: str, request=None):
    """The client receives the delivered project and rates the team."""
    project = Project.objects.select_for_update().get(pk=project.pk)
    if project.status != ProjectStatus.DELIVERED:
        raise ApiError(409, "not_delivered", "المشروع مو بانتظار الاستلام.")
    for a in _team(project):
        Rating.objects.create(
            project=project,
            rater=client_user,
            ratee=a.programmer.user,
            direction=RatingDirection.CLIENT_TO_PROGRAMMER,
            quality=quality,
            timeliness=timeliness,
            comment=comment,
        )
    _start_warranty(project, client_user, "client accepted")
    audit("project.accept", actor=client_user, target=project, data={"quality": quality}, request=request)
    return project


@transaction.atomic
def rate_client(project: Project, programmer_user, *, quality: int, timeliness: int, comment: str):
    if project.status not in {"delivered", "rated", "warranty", "closed"}:
        raise ApiError(409, "too_early", "تكدر تقيّم العميل بعد التسليم.")
    if project.origin != Origin.CLIENT or project.organization is None:
        raise ApiError(409, "no_client", "ماكو عميل لهالمشروع.")
    owner = project.organization.memberships.filter(role="owner").select_related("user").first()
    if owner is None:
        raise ApiError(409, "no_client", "ماكو عميل لهالمشروع.")
    rating, created = Rating.objects.get_or_create(
        project=project,
        rater=programmer_user,
        ratee=owner.user,
        direction=RatingDirection.PROGRAMMER_TO_CLIENT,
        defaults={"quality": quality, "timeliness": timeliness, "comment": comment},
    )
    if not created:
        raise ApiError(409, "already_rated", "قيّمت هالعميل من قبل.")
    return rating


def auto_accept_overdue() -> int:
    """Clients who don't respond within ACCEPT_DAYS are taken to have accepted, without a rating."""
    cutoff = timezone.now() - timedelta(days=_days("ACCEPT_DAYS", 7))
    count = 0
    for project in Project.objects.filter(status=ProjectStatus.DELIVERED, delivered_at__lte=cutoff):
        with transaction.atomic():
            _start_warranty(project, None, "auto-accepted: no client response")
        count += 1
    return count


def close_due() -> int:
    count = 0
    for project in Project.objects.filter(
        status=ProjectStatus.WARRANTY, warranty_ends_at__lte=timezone.now()
    ):
        close(project)
        count += 1
    return count


# ---------- points ----------


def _final_reviewer_rating(project: Project) -> int | None:
    review = (
        Review.objects.filter(project=project, target_kind=ReviewTarget.PROJECT, rating__isnull=False)
        .order_by("-created_at")
        .first()
    )
    return review.rating if review else None


def _task_share(project: Project, profile: ProgrammerProfile) -> float:
    """Share of the done work by task weight; tasks with several assignees are split evenly."""
    total = mine = 0.0
    for task in Task.objects.filter(project=project, status=TaskStatus.DONE).prefetch_related("assignees"):
        people = list(task.assignees.all())
        total += task.weight
        if profile in people:
            mine += task.weight / len(people)
    return mine / total if total else 0.0


def project_points(project: Project, assignment: Assignment) -> dict:
    profile = assignment.programmer
    base = BASE_POINTS[project.difficulty]

    # The clock starts when the project starts, so a backup who joined late inherits the same deadline.
    started = project.assignments.order_by("joined_at").values_list("joined_at", flat=True).first()
    deadline = timezone.localdate(started or assignment.joined_at) + timedelta(
        days=project.expected_duration_days
    )
    delivered = timezone.localdate(project.delivered_at or timezone.now())
    late = (delivered - deadline).days
    time_f = 1.0 if late <= 0 else 0.8 if late <= 3 else 0.5

    reviewer = _final_reviewer_rating(project) or 3
    client = None
    if project.category == Category.PAID:
        r = Rating.objects.filter(
            project=project, ratee=profile.user, direction=RatingDirection.CLIENT_TO_PROGRAMMER
        ).first()
        client = r.quality if r else None
    quality_f = (0.6 * reviewer + 0.4 * client) / 5 if client is not None else reviewer / 5

    share, team_f = 1.0, 1.0
    if project.mode == Mode.TEAM:
        share, team_f = _task_share(project, profile), TEAM_BONUS

    # "First pass": no milestone of the project needed changes in review.
    first_pass = not Review.objects.filter(
        project=project, target_kind=ReviewTarget.MILESTONE, decision=Review.Decision.CHANGES_REQUESTED
    ).exists()
    first_f = FIRST_PASS_BONUS if first_pass else 1.0

    points = round(base * time_f * quality_f * share * team_f * first_f)
    return {
        "points": points,
        "base": base,
        "days_late": late,
        "time": time_f,
        "reviewer_rating": reviewer,
        "client_rating": client,
        "quality": round(quality_f, 3),
        "share": round(share, 3),
        "team_bonus": team_f,
        "first_pass": first_pass,
        "first_pass_bonus": first_f,
    }


def refresh_total(profile: ProgrammerProfile) -> int:
    total = profile.points_entries.aggregate(s=Sum("points"))["s"] or 0
    ProgrammerProfile.objects.filter(pk=profile.pk).update(total_points=total)
    profile.total_points = total
    return total


# ---------- levels ----------


def level_stats(profile: ProgrammerProfile) -> dict:
    done = Assignment.objects.filter(programmer=profile, status=AssignmentStatus.COMPLETED)
    avg = Certificate.objects.filter(
        programmer=profile, revoked_at__isnull=True, reviewer_rating__isnull=False
    ).aggregate(a=Avg("reviewer_rating"))["a"]
    return {
        "points": profile.total_points,
        "projects": done.count(),
        "team_projects": done.filter(project__mode=Mode.TEAM).count(),
        "avg": round(avg, 2) if avg is not None else None,
        "disputes_lost": disputes_lost_by(profile),
    }


def requirements_for(level: str, stats: dict) -> list[dict]:
    rules = LEVEL_RULES[level]
    out = []
    for key, needed in rules.items():
        have = stats.get(key)
        if have is None:
            met = False
        elif key in AT_MOST:
            met = have <= needed
        else:
            met = have >= needed
        out.append({"key": key, "needed": needed, "have": have, "met": met})
    return out


def check_level(profile: ProgrammerProfile) -> list[str]:
    """Promote as far as the rules allow. Levels never go down."""
    promoted = []
    while (target := NEXT_LEVEL.get(profile.level)) is not None:
        stats = level_stats(profile)
        reqs = requirements_for(target, stats)
        if not all(r["met"] for r in reqs):
            break
        LevelChange.objects.create(
            programmer=profile, from_level=profile.level, to_level=target, reason=stats
        )
        profile.level = target
        profile.save(update_fields=["level", "updated_at"])
        promoted.append(target)
    return promoted


# ---------- closing ----------


def public_title(project: Project) -> str:
    if not project.confidential:
        return project.title
    sector = project.organization.sector if project.organization and project.organization.sector else ""
    return f"مشروع سري لعميل بقطاع {sector}" if sector else "مشروع سري لعميل"


@transaction.atomic
def close(project: Project, actor=None) -> list[Certificate]:
    project = (
        Project.objects.select_for_update(of=("self",))
        .select_related("organization", "reviewer_link__reviewer")
        .get(pk=project.pk)
    )
    if project.status != ProjectStatus.WARRANTY:
        raise ApiError(409, "not_in_warranty", "المشروع مو بفترة الضمان.")
    project.closed_at = timezone.now()
    project.save(update_fields=["closed_at", "updated_at"])
    project.transition(ProjectStatus.CLOSED, actor=actor)

    link = getattr(project, "reviewer_link", None)
    reviewer_rating = _final_reviewer_rating(project)
    techs = list(project.technologies.values_list("name", flat=True))
    certificates = []
    for a in _team(project):
        breakdown = project_points(project, a)
        PointsEntry.objects.create(
            programmer=a.programmer,
            kind=PointsKind.PROJECT,
            points=breakdown["points"],
            project=project,
            breakdown=breakdown,
        )
        a.status, a.left_at = AssignmentStatus.COMPLETED, project.closed_at
        a.save(update_fields=["status", "left_at", "updated_at"])
        refresh_total(a.programmer)
        cert = Certificate.objects.create(
            programmer=a.programmer,
            project=project,
            programmer_name=a.programmer.user.full_name,
            public_title=public_title(project),
            role_title=a.seat.role_title,
            category=project.category,
            difficulty=project.difficulty,
            technologies=techs,
            reviewer_name=link.reviewer.full_name if link else "",
            reviewer_rating=reviewer_rating,
            points=breakdown["points"],
            completed_on=timezone.localdate(project.delivered_at or project.closed_at),
        )
        certificates.append(cert)
        check_level(a.programmer)
    audit("project.close", actor=actor, target=project, data={"certificates": len(certificates)})

    from apps.execution.tasks import finalize_repo

    transaction.on_commit(lambda: finalize_repo.delay(str(project.pk)))
    return certificates


@transaction.atomic
def close_training(project: Project) -> None:
    """Training projects have no client: they close as soon as the supervisor delivers."""
    project = Project.objects.select_for_update().get(pk=project.pk)
    if project.status != ProjectStatus.DELIVERED or project.origin != Origin.PLATFORM:
        return
    project.transition(ProjectStatus.RATED, reason="training: no client")
    project.warranty_ends_at = timezone.now()
    project.save(update_fields=["warranty_ends_at", "updated_at"])
    project.transition(ProjectStatus.WARRANTY)
    close(project)
