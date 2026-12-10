"""Team projects (design sprint 7): the lead, the task board, contribution by weight, and backups."""

from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.core.audit import audit
from apps.core.errors import ApiError
from apps.notifications import events
from apps.projects.models import (
    Application,
    Assignment,
    AssignmentStatus,
    LeaveReason,
    Project,
    ProjectSeat,
    SeatStatus,
)
from apps.projects.services import REFILL_STATUSES, can_apply, is_backup_candidate, rank

from . import github
from .models import Task, TaskStatus

# Leaving costs points and a pause before the next project; a supervisor can excuse a withdrawal.
PENALTY = {LeaveReason.WITHDREW: 30, LeaveReason.INACTIVE: 50}
COOLDOWN_DAYS = {LeaveReason.WITHDREW: 7, LeaveReason.INACTIVE: 30}
LEAVE_STATUSES = REFILL_STATUSES
IMBALANCE = 0.25  # a member's share of done work this far from the seat weight is flagged
IMBALANCE_MIN_WEIGHT = 6  # ... once enough work is done for the comparison to mean something


def sync_repo(project: Project) -> None:
    if not github.enabled():
        return
    from .tasks import sync_access

    pk = str(project.pk)
    transaction.on_commit(lambda: sync_access.delay(pk))


# ---------- who leads ----------


def lead_assignment(user, project: Project) -> Assignment | None:
    return (
        Assignment.objects.filter(
            project=project, programmer__user=user, status=AssignmentStatus.ACTIVE, role="lead"
        )
        .select_related("programmer")
        .first()
    )


def can_plan(user, project: Project, role: str) -> bool:
    """Creating and assigning tasks: the supervisor, admins, and the team lead."""
    return role in {"reviewer", "admin"} or (
        role == "programmer" and lead_assignment(user, project) is not None
    )


# ---------- the board ----------


def _team_profiles(project: Project) -> dict:
    return {
        str(a.programmer_id): a.programmer
        for a in project.assignments.select_related("programmer__user").filter(status=AssignmentStatus.ACTIVE)
    }


@transaction.atomic
def set_assignees(task: Task, actor, ids: list, request=None) -> Task:
    if task.status == TaskStatus.DONE:
        raise ApiError(409, "task_done", "التاسك منجز؛ ما يتغير المكلّفين.")
    team = _team_profiles(task.project)
    wanted = {str(i) for i in ids}
    if unknown := wanted - team.keys():
        raise ApiError(422, "not_in_team", "المكلّف لازم يكون من فريق المشروع.", {"unknown": sorted(unknown)})
    before = {str(i) for i in task.assignees.values_list("pk", flat=True)}
    task.assignees.set([team[i] for i in wanted])
    audit("task.assign", actor=actor, target=task, data={"assignees": sorted(wanted)}, request=request)
    if added := [team[i].user for i in wanted - before]:
        events.task_assigned(task, added)
    return task


@transaction.atomic
def claim(task: Task, user, request=None) -> Task:
    """A team member picks up an unassigned task from the board."""
    task = Task.objects.select_for_update().get(pk=task.pk)
    if task.project.status not in REFILL_STATUSES:
        raise ApiError(409, "project_not_in_progress", "المشروع مو قيد التنفيذ.")
    if task.status != TaskStatus.TODO:
        raise ApiError(409, "not_todo", "تكدر تاخذ تاسك بعده ما بادي بس.")
    if task.assignees.exists():
        raise ApiError(409, "already_assigned", "التاسك عنده مكلّف.")
    me = _team_profiles(task.project)
    profile = next((p for p in me.values() if p.user_id == user.pk), None)
    if profile is None:
        raise ApiError(403, "forbidden", "التاسكات لفريق المشروع بس.")
    task.assignees.set([profile])
    audit("task.claim", actor=user, target=task, request=request)
    return task


# ---------- contribution ----------


def contribution(project: Project) -> dict:
    """Done work by task weight per member (shared tasks split evenly), next to each seat's weight."""
    done_total = 0.0
    done: dict = {}
    load: dict = {}
    for task in project.tasks.prefetch_related("assignees"):
        people = [p.pk for p in task.assignees.all()]
        if task.status == TaskStatus.DONE:
            done_total += task.weight
        for pk in people:
            bucket = done if task.status == TaskStatus.DONE else load
            bucket[pk] = bucket.get(pk, 0.0) + task.weight / len(people)

    members = []
    assignments = project.assignments.select_related("programmer__user", "seat").order_by(
        "seat__position", "joined_at"
    )
    for a in assignments:
        share = done.get(a.programmer_id, 0.0) / done_total if done_total else 0.0
        expected = a.seat.weight_percent / 100
        members.append(
            {
                "assignment_id": a.pk,
                "programmer_id": a.programmer_id,
                "full_name": a.programmer.user.full_name,
                "github_username": a.programmer.github_username,
                "seat_id": a.seat_id,
                "role_title": a.seat.role_title,
                "is_lead": a.role == "lead",
                "is_backup": a.is_backup,
                "status": a.status,
                "leave_reason": a.leave_reason,
                "joined_at": a.joined_at,
                "seat_weight": a.seat.weight_percent,
                "done_weight": round(done.get(a.programmer_id, 0.0), 2),
                "open_weight": round(load.get(a.programmer_id, 0.0), 2),
                "share": round(share, 3),
                "imbalanced": a.status == AssignmentStatus.ACTIVE
                and done_total >= IMBALANCE_MIN_WEIGHT
                and abs(share - expected) > IMBALANCE,
            }
        )
    return {"done_weight": done_total, "members": members}


# ---------- leaving ----------


def _penalise(assignment: Assignment, reason: str) -> int:
    points = PENALTY.get(reason, 0)
    if not points:
        return 0
    from apps.progress.models import PointsEntry, PointsKind
    from apps.progress.services import refresh_total

    kind = (
        PointsKind.WITHDRAWAL_PENALTY if reason == LeaveReason.WITHDREW else PointsKind.DISAPPEARANCE_PENALTY
    )
    PointsEntry.objects.create(
        programmer=assignment.programmer,
        kind=kind,
        points=-points,
        project=assignment.project,
        breakdown={"reason": reason, "penalty": points},
    )
    profile = assignment.programmer
    profile.cooldown_until = timezone.now() + timedelta(days=COOLDOWN_DAYS[reason])
    profile.save(update_fields=["cooldown_until", "updated_at"])
    refresh_total(profile)
    return points


@transaction.atomic
def leave(assignment: Assignment, actor, *, reason: str, note: str, request=None) -> Assignment:
    """The programmer withdraws, or the supervisor takes them off the seat. The seat becomes vacant."""
    assignment = (
        Assignment.objects.select_for_update()
        .select_related("project", "seat", "programmer")
        .get(pk=assignment.pk)
    )
    project = assignment.project
    if assignment.status != AssignmentStatus.ACTIVE:
        raise ApiError(409, "not_active", "هالمبرمج مو بالفريق حالياً.")
    if project.status not in LEAVE_STATUSES:
        raise ApiError(409, "project_not_in_progress", "الانسحاب والاستبدال أثناء التنفيذ بس.")
    if len(note.strip()) < 10:
        raise ApiError(422, "note_required", "اكتب السبب بوضوح (10 أحرف على الأقل).")
    now = timezone.now()
    assignment.status = (
        AssignmentStatus.WITHDRAWN if reason == LeaveReason.WITHDREW else AssignmentStatus.REPLACED
    )
    assignment.left_at, assignment.leave_reason, assignment.leave_note = now, reason, note.strip()
    assignment.save(update_fields=["status", "left_at", "leave_reason", "leave_note", "updated_at"])

    seat = assignment.seat
    seat.status = SeatStatus.VACANT
    seat.save(update_fields=["status", "updated_at"])

    # Unfinished tasks go back to the board; done work stays credited to whoever did it.
    for task in Task.objects.filter(project=project, assignees=assignment.programmer).exclude(
        status=TaskStatus.DONE
    ):
        task.assignees.remove(assignment.programmer)

    penalty = _penalise(assignment, reason)
    sync_repo(project)
    audit(
        "assignment.leave",
        actor=actor,
        target=assignment,
        data={"reason": reason, "penalty": penalty},
        request=request,
    )
    events.member_left(assignment, penalty)
    return assignment


@transaction.atomic
def excuse(assignment: Assignment, actor, *, note: str, request=None) -> Assignment:
    """The supervisor accepts the reason for a withdrawal: the penalty and the pause are lifted."""
    assignment = Assignment.objects.select_for_update().select_related("programmer").get(pk=assignment.pk)
    if assignment.leave_reason != LeaveReason.WITHDREW:
        raise ApiError(409, "not_excusable", "هذا مو انسحاب ينتظر قرار.")
    if len(note.strip()) < 10:
        raise ApiError(422, "note_required", "اكتب ليش العذر مقبول.")
    from apps.progress.models import PointsEntry, PointsKind
    from apps.progress.services import refresh_total

    points = PENALTY[LeaveReason.WITHDREW]
    PointsEntry.objects.create(
        programmer=assignment.programmer,
        kind=PointsKind.MANUAL,
        points=points,
        project=assignment.project,
        breakdown={"reason": "withdrawal_excused", "refund": points, "note": note.strip()},
    )
    profile = assignment.programmer
    profile.cooldown_until = None
    profile.save(update_fields=["cooldown_until", "updated_at"])
    refresh_total(profile)
    assignment.leave_reason = LeaveReason.EXCUSED
    assignment.save(update_fields=["leave_reason", "updated_at"])
    audit("assignment.excuse", actor=actor, target=assignment, data={"note": note.strip()}, request=request)
    return assignment


# ---------- backups ----------


def _vacant(seat: ProjectSeat) -> None:
    if seat.project.status not in REFILL_STATUSES:
        raise ApiError(409, "project_not_in_progress", "تعبئة المقاعد أثناء التنفيذ بس.")
    if seat.status == SeatStatus.FILLED:
        raise ApiError(409, "seat_taken", "المقعد مشغول.")


def backups(seat: ProjectSeat) -> list[dict]:
    """Runners-up from the first round, plus anyone who applied after the seat reopened."""
    _vacant(seat)
    apps = (
        Application.objects.filter(seat=seat)
        .filter(
            Q(status__in=["submitted", "shortlisted"])
            | Q(status="rejected", decision_note__in=["seat_filled", "project_full"])
        )
        .select_related("programmer__user")
    )
    out = []
    for app in apps:
        score, breakdown = rank(app.programmer, seat)
        out.append(
            {
                "application_id": app.pk,
                "programmer_id": app.programmer_id,
                "full_name": app.programmer.user.full_name,
                "level": app.programmer.level,
                "slug": app.programmer.public_slug,
                "motivation": app.motivation,
                "score": score,
                "breakdown": breakdown,
                "source": "runner_up" if is_backup_candidate(app) else "new",
                "blocked": can_apply(app.programmer, seat, for_selection=True),
            }
        )
    out.sort(key=lambda c: (bool(c["blocked"]), -c["score"]))
    return out


@transaction.atomic
def reopen_seat(seat: ProjectSeat, actor, request=None) -> ProjectSeat:
    seat = ProjectSeat.objects.select_for_update().select_related("project").get(pk=seat.pk)
    _vacant(seat)
    seat.status = SeatStatus.OPEN
    seat.save(update_fields=["status", "updated_at"])
    audit("seat.reopen", actor=actor, target=seat, request=request)
    return seat
