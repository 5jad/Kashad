"""Solo execution: milestones, tasks, human review and delivery."""

import re
from datetime import date

from django.db import transaction
from django.db.models import Max, Sum
from django.utils import timezone

from apps.core.audit import audit
from apps.core.errors import ApiError
from apps.notifications import events
from apps.organizations.models import OrganizationMember
from apps.profiles.models import ProgrammerProfile
from apps.projects.models import Assignment, AssignmentStatus, Category, Project, ProjectStatus
from apps.projects.services import can_review

from .models import Milestone, MilestoneStatus, Review, ReviewTarget, Task, TaskComment, TaskStatus

WORK_STATUSES = {ProjectStatus.IN_PROGRESS, ProjectStatus.AT_RISK}
PR_URL = re.compile(r"^https://github\.com/[\w.-]+/[\w.-]+/pull/\d+/?$")


# ---------- who is who ----------


def active_programmers(project: Project) -> list[ProgrammerProfile]:
    return [
        a.programmer
        for a in Assignment.objects.select_related("programmer__user").filter(
            project=project, status=AssignmentStatus.ACTIVE
        )
    ]


def role_in(user, project: Project) -> str | None:
    """programmer | reviewer | admin | client | None (strongest first)."""
    if user is None or not user.is_authenticated:
        return None
    if user.is_staff:
        return "admin"
    if can_review(user, project):
        return "reviewer"
    if Assignment.objects.filter(
        project=project,
        programmer__user=user,
        status__in=[AssignmentStatus.ACTIVE, AssignmentStatus.COMPLETED],
    ).exists():
        return "programmer"
    if (
        project.organization_id
        and OrganizationMember.objects.filter(user=user, organization_id=project.organization_id).exists()
    ):
        return "client"
    return None


def require_role(user, project: Project, *roles: str) -> str:
    role = role_in(user, project)
    if role is None:
        raise ApiError(404, "not_found", "المشروع غير موجود.")
    if role not in roles:
        raise ApiError(403, "forbidden", "ما عندك صلاحية لهذا الإجراء.")
    return role


def _require_working(project: Project) -> None:
    if project.status not in WORK_STATUSES:
        raise ApiError(409, "project_not_in_progress", "المشروع مو قيد التنفيذ.")


# ---------- milestones ----------


@transaction.atomic
def create_milestone(
    project: Project, actor, *, title: str, description: str, due_date: date, amount, request=None
):
    _require_working(project)
    if due_date < timezone.localdate():
        raise ApiError(422, "due_in_past", "تاريخ التسليم لازم يكون بالمستقبل.")
    if amount is not None:
        if project.category != Category.PAID:
            raise ApiError(422, "amount_not_allowed", "المبالغ للمشاريع المدفوعة فقط.")
        used = project.milestones.aggregate(s=Sum("amount"))["s"] or 0
        if used + amount > (project.price_amount or 0):
            raise ApiError(422, "amount_exceeds_price", "مجموع مبالغ المراحل أكبر من سعر المشروع.")
    Project.objects.select_for_update().get(pk=project.pk)  # serialises "order" numbering
    order = (project.milestones.aggregate(m=Max("order"))["m"] or 0) + 1
    m = Milestone.objects.create(
        project=project, order=order, title=title, description=description, due_date=due_date, amount=amount
    )
    audit("milestone.create", actor=actor, target=m, request=request)
    return m


@transaction.atomic
def review_milestone(m: Milestone, actor, *, decision: str, comments: str, request=None) -> Milestone:
    if m.status != MilestoneStatus.IN_REVIEW:
        raise ApiError(409, "not_in_review", "المرحلة مو بانتظار المراجعة.")
    if decision == Review.Decision.CHANGES_REQUESTED:
        if len(comments.strip()) < 10:
            raise ApiError(422, "comments_required", "اكتب شنو المطلوب تعديله.")
        m.transition(MilestoneStatus.IN_PROGRESS, actor=actor, reason=comments)
    else:
        m.approved_by, m.approved_at = actor, timezone.now()
        m.save(update_fields=["approved_by", "approved_at", "updated_at"])
        m.transition(MilestoneStatus.APPROVED, actor=actor)
    Review.objects.create(
        project=m.project,
        target_kind=ReviewTarget.MILESTONE,
        milestone=m,
        reviewer=actor,
        decision=decision,
        round=m.reviews.count() + 1,
        comments=comments,
    )
    audit("milestone.review", actor=actor, target=m, data={"decision": decision}, request=request)
    events.milestone_reviewed(m, decision == Review.Decision.APPROVED)
    return m


def _sync_milestone(m: Milestone, actor) -> None:
    """Keep the milestone status in step with its tasks."""
    statuses = set(m.tasks.values_list("status", flat=True))
    if m.status == MilestoneStatus.PENDING and statuses - {TaskStatus.TODO}:
        m.transition(MilestoneStatus.IN_PROGRESS, actor=actor)
    if m.status == MilestoneStatus.IN_PROGRESS and statuses == {TaskStatus.DONE}:
        m.transition(MilestoneStatus.IN_REVIEW, actor=actor, reason="all tasks done")
    elif m.status == MilestoneStatus.IN_REVIEW and statuses != {TaskStatus.DONE}:
        m.transition(MilestoneStatus.IN_PROGRESS, actor=actor, reason="new or reopened task")


# ---------- tasks ----------


@transaction.atomic
def create_task(
    project: Project, actor, *, milestone: Milestone, assignee_ids=None, request=None, **fields
) -> Task:
    _require_working(project)
    if milestone.project_id != project.pk:
        raise ApiError(422, "wrong_milestone", "المرحلة مو تابعة لهالمشروع.")
    if milestone.status in {MilestoneStatus.APPROVED, MilestoneStatus.RELEASED}:
        raise ApiError(409, "milestone_closed", "المرحلة معتمدة؛ ما تنضاف إلها تاسكات.")
    team = {p.pk: p for p in active_programmers(project)}
    if assignee_ids:
        if unknown := {str(i) for i in assignee_ids} - {str(k) for k in team}:
            raise ApiError(
                422, "not_in_team", "المكلّف لازم يكون من فريق المشروع.", {"unknown": sorted(unknown)}
            )
        assignees = [p for k, p in team.items() if str(k) in {str(i) for i in assignee_ids}]
    else:
        assignees = list(team.values()) if len(team) == 1 else []
    Project.objects.select_for_update().get(pk=project.pk)
    number = (project.tasks.aggregate(m=Max("number"))["m"] or 0) + 1
    task = Task.objects.create(project=project, milestone=milestone, number=number, **fields)
    task.assignees.set(assignees)
    _sync_milestone(milestone, actor)
    audit("task.create", actor=actor, target=task, request=request)
    events.task_assigned(task, [p.user for p in assignees])
    return task


def is_assignee(user, task: Task) -> bool:
    return task.assignees.filter(user=user).exists()


@transaction.atomic
def start_task(task: Task, actor, request=None) -> Task:
    _require_working(task.project)
    task.transition(TaskStatus.IN_PROGRESS, actor=actor)
    _sync_milestone(task.milestone, actor)
    audit("task.start", actor=actor, target=task, request=request)
    return task


@transaction.atomic
def submit_task(task: Task, actor, *, pr_url: str, note: str, request=None) -> Task:
    _require_working(task.project)
    if task.status != TaskStatus.IN_PROGRESS:
        raise ApiError(409, "not_in_progress", "التاسك لازم يكون قيد العمل حتى تسلّمه.")
    pr_url = (pr_url or task.pr_url).strip()
    if not PR_URL.match(pr_url):
        raise ApiError(
            422,
            "pr_required",
            "حط رابط الـ Pull Request على GitHub.",
            {"fields": {"pr_url": "رابط PR مطلوب"}},
        )
    task.pr_url = pr_url
    task.save(update_fields=["pr_url", "updated_at"])
    if note.strip():
        TaskComment.objects.create(task=task, author=actor, body=note.strip())
    task.transition(TaskStatus.IN_REVIEW, actor=actor)
    audit("task.submit", actor=actor, target=task, request=request)
    events.task_submitted(task)
    return task


@transaction.atomic
def review_task(task: Task, actor, *, decision: str, comments: str, rating: int | None, request=None) -> Task:
    if task.status != TaskStatus.IN_REVIEW:
        raise ApiError(409, "not_in_review", "التاسك مو بانتظار المراجعة.")
    if task.assignees.filter(user=actor).exists():
        raise ApiError(403, "own_work", "ما تكدر تراجع شغلك.")
    task.review_round += 1
    if decision == Review.Decision.APPROVED:
        if rating is None:
            raise ApiError(422, "rating_required", "قيّم الشغل من 1 إلى 5.")
        task.approved_by, task.approved_at = actor, timezone.now()
        task.save(update_fields=["review_round", "approved_by", "approved_at", "updated_at"])
        task.transition(TaskStatus.DONE, actor=actor)
    else:
        if len(comments.strip()) < 10:
            raise ApiError(422, "comments_required", "اكتب ملاحظات واضحة للتعديل.")
        rating = None
        task.save(update_fields=["review_round", "updated_at"])
        task.transition(TaskStatus.IN_PROGRESS, actor=actor, reason=comments)
    Review.objects.create(
        project=task.project,
        target_kind=ReviewTarget.TASK,
        task=task,
        reviewer=actor,
        decision=decision,
        round=task.review_round,
        comments=comments,
        rating=rating,
    )
    _sync_milestone(task.milestone, actor)
    audit(
        "task.review",
        actor=actor,
        target=task,
        data={"decision": decision, "rating": rating},
        request=request,
    )
    events.task_reviewed(task, decision == Review.Decision.APPROVED)
    return task


# ---------- delivery ----------


@transaction.atomic
def deliver(project: Project, actor, *, comments: str, rating: int, request=None) -> Project:
    """Final review by the supervisor: every milestone approved → delivered to the client."""
    _require_working(project)
    milestones = list(project.milestones.all())
    if not milestones:
        raise ApiError(409, "no_milestones", "المشروع ما بي مراحل.")
    if any(m.status not in {MilestoneStatus.APPROVED, MilestoneStatus.RELEASED} for m in milestones):
        raise ApiError(409, "milestones_open", "كل المراحل لازم تكون معتمدة قبل التسليم.")
    if project.status == ProjectStatus.AT_RISK:
        project.transition(ProjectStatus.IN_PROGRESS, actor=actor)
    project.transition(ProjectStatus.FINAL_REVIEW, actor=actor)
    Review.objects.create(
        project=project,
        target_kind=ReviewTarget.PROJECT,
        reviewer=actor,
        decision=Review.Decision.APPROVED,
        comments=comments,
        rating=rating,
    )
    project.delivered_at = timezone.now()
    project.save(update_fields=["delivered_at", "updated_at"])
    project.transition(ProjectStatus.DELIVERED, actor=actor, reason=comments)
    audit("project.deliver", actor=actor, target=project, data={"rating": rating}, request=request)
    return project
