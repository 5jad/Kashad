import json
from datetime import date, datetime
from typing import Literal
from uuid import UUID

from django.db.models import Prefetch, Q
from django.shortcuts import get_object_or_404
from ninja import Router, Schema, Status
from pydantic import Field

from apps.accounts.permissions import RoleAuth, authenticated
from apps.core.errors import ApiError
from apps.projects.models import Assignment, LeaveReason, Project, ProjectSeat

from . import github, services, team, webhooks
from .models import Milestone, Task, TaskComment

router = Router(tags=["execution"], auth=authenticated)
review_router = Router(tags=["review: execution"], auth=RoleAuth("reviewer", "admin"))
webhook_router = Router(tags=["github"], auth=None)


# ---------- schemas ----------


class PersonOut(Schema):
    id: UUID
    full_name: str
    github_username: str


class TaskOut(Schema):
    id: UUID
    number: int
    milestone_id: UUID
    title: str
    description: str
    status: str
    priority: str
    weight: int
    due_date: date | None
    github_branch: str
    pr_url: str
    review_round: int
    assignees: list[PersonOut]
    suggested_branch: str


class MilestoneOut(Schema):
    id: UUID
    order: int
    title: str
    description: str
    due_date: date
    amount: int | None
    status: str
    tasks: list[TaskOut]


class WorkspaceOut(Schema):
    id: UUID
    title: str
    status: str
    category: str
    currency: str
    my_role: str
    mode: str
    is_lead: bool
    can_plan: bool
    my_programmer_id: UUID | None
    github_repo: str
    github_enabled: bool
    reviewer_name: str | None
    team: list[PersonOut]
    milestones: list[MilestoneOut]
    can_deliver: bool
    delivered_at: datetime | None


class CommentOut(Schema):
    id: UUID
    author_name: str
    body: str
    created_at: datetime


class ReviewOut(Schema):
    decision: str
    round: int
    comments: str
    rating: int | None
    reviewer_name: str
    created_at: datetime


class TaskDetailOut(TaskOut):
    project_id: UUID
    project_title: str
    my_role: str
    is_mine: bool
    comments: list[CommentOut]
    reviews: list[ReviewOut]


class ActivityOut(Schema):
    kind: str
    action: str
    actor_github: str
    title: str
    url: str
    sha: str
    pr_number: int | None
    branch: str
    task_number: int | None
    occurred_at: datetime


class MilestoneIn(Schema):
    title: str = Field(min_length=3, max_length=150)
    description: str = Field(default="", max_length=5000)
    due_date: date
    amount: int | None = Field(default=None, gt=0)


class TaskIn(Schema):
    milestone_id: UUID
    title: str = Field(min_length=3, max_length=150)
    description: str = Field(default="", max_length=10000)
    priority: Literal["high", "medium", "low"] = "medium"
    weight: Literal[1, 2, 3] = 1
    due_date: date | None = None
    assignee_ids: list[UUID] = Field(default_factory=list, max_length=5)


class TaskUpdateIn(Schema):
    # assignee fields
    github_branch: str | None = Field(default=None, max_length=200)
    # reviewer fields
    title: str | None = Field(default=None, min_length=3, max_length=150)
    description: str | None = Field(default=None, max_length=10000)
    priority: Literal["high", "medium", "low"] | None = None
    weight: Literal[1, 2, 3] | None = None
    due_date: date | None = None
    # planners (supervisor, admin, team lead)
    assignee_ids: list[UUID] | None = Field(default=None, max_length=5)


class SubmitIn(Schema):
    pr_url: str = Field(default="", max_length=200)
    note: str = Field(default="", max_length=5000)


class ReviewIn(Schema):
    decision: Literal["approved", "changes_requested"]
    comments: str = Field(default="", max_length=5000)
    rating: int | None = Field(default=None, ge=1, le=5)


class CommentIn(Schema):
    body: str = Field(min_length=1, max_length=5000)


class DeliverIn(Schema):
    comments: str = Field(min_length=10, max_length=5000)
    rating: int = Field(ge=1, le=5)


class RepoIn(Schema):
    github_repo: str = Field(pattern=r"^[\w.-]+/[\w.-]+$", max_length=140)


class QueueItemOut(Schema):
    kind: Literal["task", "milestone"]
    id: UUID
    project_id: UUID
    project_title: str
    title: str
    number: int | None
    round: int
    pr_url: str
    waiting_since: datetime


# ---------- helpers ----------


def _person(p) -> dict:
    return {"id": p.id, "full_name": p.user.full_name, "github_username": p.github_username}


def _task(t: Task) -> dict:
    slug = "-".join(t.title.lower().split())[:30]
    ascii_slug = "".join(ch for ch in slug if ch.isascii() and (ch.isalnum() or ch == "-")).strip("-")
    return {
        "id": t.id,
        "number": t.number,
        "milestone_id": t.milestone_id,
        "title": t.title,
        "description": t.description,
        "status": t.status,
        "priority": t.priority,
        "weight": t.weight,
        "due_date": t.due_date,
        "github_branch": t.github_branch,
        "pr_url": t.pr_url,
        "review_round": t.review_round,
        "assignees": [_person(p) for p in t.assignees.all()],
        "suggested_branch": f"task/{t.number}" + (f"-{ascii_slug}" if ascii_slug else ""),
    }


def _project(request, project_id: UUID) -> tuple[Project, str]:
    project = get_object_or_404(Project.objects.select_related("reviewer_link__reviewer"), pk=project_id)
    role = services.require_role(request.auth, project, "programmer", "reviewer", "admin", "client")
    return project, role


def _workspace(project: Project, role: str, user=None) -> dict:
    tasks_qs = Task.objects.prefetch_related("assignees__user")
    milestones = project.milestones.prefetch_related(Prefetch("tasks", queryset=tasks_qs))
    link = getattr(project, "reviewer_link", None)
    ms = list(milestones)
    return {
        "id": project.id,
        "title": project.title,
        "status": project.status,
        "category": project.category,
        "currency": project.currency,
        "my_role": role,
        "mode": project.mode,
        "is_lead": role == "programmer" and team.lead_assignment(user, project) is not None,
        "can_plan": user is not None and team.can_plan(user, project, role),
        "my_programmer_id": next(
            (p.pk for p in services.active_programmers(project) if user and p.user_id == user.pk), None
        ),
        "github_repo": project.github_repo if role != "client" else "",
        "github_enabled": github.enabled(),
        "reviewer_name": link.reviewer.full_name if link else None,
        "team": [_person(p) for p in services.active_programmers(project)],
        "milestones": [
            {
                "id": m.id,
                "order": m.order,
                "title": m.title,
                "description": m.description,
                "due_date": m.due_date,
                "amount": m.amount,
                "status": m.status,
                "tasks": [_task(t) for t in m.tasks.all()],
            }
            for m in ms
        ],
        "can_deliver": role in {"reviewer", "admin"}
        and project.status in services.WORK_STATUSES
        and bool(ms)
        and all(m.status in {"approved", "released"} for m in ms),
        "delivered_at": project.delivered_at,
    }


def _task_obj(request, task_id: UUID) -> tuple[Task, str]:
    task = get_object_or_404(
        Task.objects.select_related("project__reviewer_link__reviewer", "milestone").prefetch_related(
            "assignees__user"
        ),
        pk=task_id,
    )
    role = services.require_role(request.auth, task.project, "programmer", "reviewer", "admin", "client")
    return task, role


def _task_detail(task: Task, role: str, user) -> dict:
    return {
        **_task(task),
        "project_id": task.project_id,
        "project_title": task.project.title,
        "my_role": role,
        "is_mine": role == "programmer" and services.is_assignee(user, task),
        "comments": [
            {"id": c.id, "author_name": c.author.full_name, "body": c.body, "created_at": c.created_at}
            for c in task.comments.select_related("author")
        ],
        "reviews": [
            {
                "decision": r.decision,
                "round": r.round,
                "comments": r.comments,
                "rating": r.rating if role != "client" else None,
                "reviewer_name": r.reviewer.full_name,
                "created_at": r.created_at,
            }
            for r in task.reviews.select_related("reviewer")
        ],
    }


# ---------- workspace ----------


@router.get("/projects/{project_id}/workspace", response=WorkspaceOut)
def workspace(request, project_id: UUID):
    project, role = _project(request, project_id)
    return _workspace(project, role, request.auth)


@router.post("/projects/{project_id}/milestones", response={201: MilestoneOut})
def create_milestone(request, project_id: UUID, payload: MilestoneIn):
    project, _ = _project(request, project_id)
    services.require_role(request.auth, project, "reviewer", "admin")
    m = services.create_milestone(project, request.auth, request=request, **payload.dict())
    out = {f: getattr(m, f) for f in ("id", "order", "title", "description", "due_date", "amount", "status")}
    return Status(201, {**out, "tasks": []})


@router.post("/projects/{project_id}/tasks", response={201: TaskOut})
def create_task(request, project_id: UUID, payload: TaskIn):
    project, role = _project(request, project_id)
    if not team.can_plan(request.auth, project, role):
        raise ApiError(403, "forbidden", "إنشاء التاسكات للمشرف وقائد الفريق.")
    milestone = get_object_or_404(Milestone, pk=payload.milestone_id, project=project)
    data = payload.dict(exclude={"milestone_id", "assignee_ids"})
    task = services.create_task(
        project, request.auth, milestone=milestone, assignee_ids=payload.assignee_ids, request=request, **data
    )
    return Status(201, _task(task))


@router.get("/tasks/{task_id}", response=TaskDetailOut)
def task_detail(request, task_id: UUID):
    task, role = _task_obj(request, task_id)
    return _task_detail(task, role, request.auth)


@router.patch("/tasks/{task_id}", response=TaskDetailOut)
def update_task(request, task_id: UUID, payload: TaskUpdateIn):
    task, role = _task_obj(request, task_id)
    changes = payload.dict(exclude_unset=True)
    # The weight decides each member's share of the points, so only the supervisor sets it.
    supervisor_fields = {"title", "description", "priority", "weight", "due_date", "assignee_ids"}
    lead_fields = {"title", "description", "priority", "due_date", "assignee_ids"}
    allowed: set = set()
    if role in {"reviewer", "admin"}:
        allowed = supervisor_fields | {"github_branch"}
    elif role == "programmer":
        if team.lead_assignment(request.auth, task.project) is not None:
            allowed |= lead_fields
        if services.is_assignee(request.auth, task):
            allowed |= {"github_branch"}
    if not allowed:
        raise ApiError(403, "forbidden", "ما تكدر تعدل هالتاسك.")
    if forbidden := set(changes) - allowed:
        raise ApiError(403, "forbidden", "ما تكدر تعدل هالحقول.", {"fields": sorted(forbidden)})
    if (ids := changes.pop("assignee_ids", None)) is not None:
        team.set_assignees(task, request.auth, ids, request=request)
    for field, value in changes.items():
        if field == "github_branch":
            value = (value or "").strip()
        setattr(task, field, value)
    task.save()
    return _task_detail(task, role, request.auth)


@router.post("/tasks/{task_id}/claim", response=TaskDetailOut)
def claim_task(request, task_id: UUID):
    task, role = _task_obj(request, task_id)
    if role != "programmer":
        raise ApiError(403, "forbidden", "التاسكات لفريق المشروع بس.")
    team.claim(task, request.auth, request=request)
    task.refresh_from_db()
    return _task_detail(task, role, request.auth)


@router.post("/tasks/{task_id}/start", response=TaskDetailOut)
def start_task(request, task_id: UUID):
    task, role = _task_obj(request, task_id)
    if not services.is_assignee(request.auth, task):
        raise ApiError(403, "forbidden", "التاسك مو مكلّف بيه.")
    services.start_task(task, request.auth, request=request)
    return _task_detail(task, role, request.auth)


@router.post("/tasks/{task_id}/submit", response=TaskDetailOut)
def submit_task(request, task_id: UUID, payload: SubmitIn):
    task, role = _task_obj(request, task_id)
    if not services.is_assignee(request.auth, task):
        raise ApiError(403, "forbidden", "التاسك مو مكلّف بيه.")
    services.submit_task(task, request.auth, pr_url=payload.pr_url, note=payload.note, request=request)
    return _task_detail(task, role, request.auth)


@router.post("/tasks/{task_id}/comments", response={201: CommentOut})
def add_comment(request, task_id: UUID, payload: CommentIn):
    task, role = _task_obj(request, task_id)
    if role == "client":
        raise ApiError(403, "forbidden", "التعليقات لفريق العمل والمشرف.")
    c = TaskComment.objects.create(task=task, author=request.auth, body=payload.body.strip())
    return Status(
        201, {"id": c.id, "author_name": request.auth.full_name, "body": c.body, "created_at": c.created_at}
    )


@router.get("/projects/{project_id}/activity", response=list[ActivityOut])
def activity(request, project_id: UUID):
    project, role = _project(request, project_id)
    if role == "client":
        raise ApiError(403, "forbidden", "نشاط الكود لفريق العمل والمشرف.")
    rows = project.github_activity.select_related("task")[:100]
    return [
        {
            "kind": a.kind,
            "action": a.action,
            "actor_github": a.actor_github,
            "title": a.title,
            "url": a.url,
            "sha": a.sha[:7],
            "pr_number": a.pr_number,
            "branch": a.branch,
            "task_number": a.task.number if a.task else None,
            "occurred_at": a.occurred_at,
        }
        for a in rows
    ]


# ---------- review ----------


@review_router.get("/queue", response=list[QueueItemOut])
def review_queue(request):
    user = request.auth
    scope = Q() if user.is_staff else Q(project__reviewer_link__reviewer=user)
    items = []
    for t in (
        Task.objects.filter(scope, status="in_review").select_related("project").exclude(assignees__user=user)
    ):
        items.append(
            {
                "kind": "task",
                "id": t.id,
                "project_id": t.project_id,
                "project_title": t.project.title,
                "title": t.title,
                "number": t.number,
                "round": t.review_round + 1,
                "pr_url": t.pr_url,
                "waiting_since": t.updated_at,
            }
        )
    for m in Milestone.objects.filter(scope, status="in_review").select_related("project"):
        items.append(
            {
                "kind": "milestone",
                "id": m.id,
                "project_id": m.project_id,
                "project_title": m.project.title,
                "title": m.title,
                "number": m.order,
                "round": m.reviews.count() + 1,
                "pr_url": "",
                "waiting_since": m.updated_at,
            }
        )
    items.sort(key=lambda i: i["waiting_since"])  # oldest first
    return items


@review_router.post("/tasks/{task_id}", response=TaskDetailOut)
def review_task(request, task_id: UUID, payload: ReviewIn):
    task, _ = _task_obj(request, task_id)
    role = services.require_role(request.auth, task.project, "reviewer", "admin")
    services.review_task(
        task,
        request.auth,
        decision=payload.decision,
        comments=payload.comments,
        rating=payload.rating,
        request=request,
    )
    return _task_detail(task, role, request.auth)


@review_router.post("/milestones/{milestone_id}", response=WorkspaceOut)
def review_milestone(request, milestone_id: UUID, payload: ReviewIn):
    m = get_object_or_404(
        Milestone.objects.select_related("project__reviewer_link__reviewer"), pk=milestone_id
    )
    role = services.require_role(request.auth, m.project, "reviewer", "admin")
    services.review_milestone(
        m, request.auth, decision=payload.decision, comments=payload.comments, request=request
    )
    return _workspace(m.project, role, request.auth)


@review_router.post("/projects/{project_id}/deliver", response=WorkspaceOut)
def deliver(request, project_id: UUID, payload: DeliverIn):
    project, _ = _project(request, project_id)
    role = services.require_role(request.auth, project, "reviewer", "admin")
    services.deliver(project, request.auth, comments=payload.comments, rating=payload.rating, request=request)
    return _workspace(project, role, request.auth)


@review_router.put("/projects/{project_id}/repo", response=WorkspaceOut)
def link_repo(request, project_id: UUID, payload: RepoIn):
    """Link an existing repository by hand (used while the GitHub App is not set up)."""
    project, _ = _project(request, project_id)
    role = services.require_role(request.auth, project, "admin")
    project.github_repo = payload.github_repo
    project.save(update_fields=["github_repo", "updated_at"])
    return _workspace(project, role, request.auth)


# ---------- webhook ----------


@webhook_router.post("/github/webhook", response={200: dict, 202: dict, 401: dict})
def github_webhook(request):
    body = request.body
    if not github.verify_signature(body, request.headers.get("X-Hub-Signature-256")):
        return Status(401, {"code": "bad_signature"})
    event = request.headers.get("X-GitHub-Event", "")
    delivery = request.headers.get("X-GitHub-Delivery", "")[:64]
    if event == "ping":
        return Status(200, {"ok": True})
    try:
        payload = json.loads(body)
    except ValueError:
        return Status(202, {"stored": 0})
    return Status(200, {"stored": webhooks.handle(event, delivery, payload)})


class ResumeIn(Schema):
    note: str = Field(min_length=10, max_length=1000)


@review_router.post("/projects/{project_id}/resume", response=WorkspaceOut)
def resume_project(request, project_id: UUID, payload: ResumeIn):
    """Supervisor brings a stalled project back to work after talking to the team."""
    project = get_object_or_404(Project, pk=project_id)
    role = services.require_role(request.user, project, "reviewer", "admin")
    if project.status != "at_risk":
        raise ApiError(409, "not_at_risk", "المشروع مو متعثر.")
    project.transition("in_progress", actor=request.user, reason=payload.note)
    return _workspace(project, role, request.user)


# ---------- team ----------


class MemberOut(Schema):
    assignment_id: UUID
    programmer_id: UUID
    full_name: str
    github_username: str
    seat_id: UUID
    role_title: str
    is_lead: bool
    is_backup: bool
    status: str
    leave_reason: str
    joined_at: datetime
    seat_weight: int
    done_weight: float
    open_weight: float
    share: float
    imbalanced: bool


class SeatOut(Schema):
    id: UUID
    role_title: str
    is_lead: bool
    weight_percent: int
    required_level: str
    status: str


class TeamOut(Schema):
    mode: str
    my_role: str
    is_lead: bool
    done_weight: float
    members: list[MemberOut]
    seats: list[SeatOut]
    can_withdraw: bool


class LeaveIn(Schema):
    note: str = Field(min_length=10, max_length=1000)


class RemoveIn(LeaveIn):
    reason: Literal["inactive", "removed"]


class BackupOut(Schema):
    application_id: UUID
    programmer_id: UUID
    full_name: str
    level: str
    slug: str
    motivation: str
    score: float
    breakdown: dict
    source: Literal["runner_up", "new"]
    blocked: list[str]


def _team_out(project: Project, role: str, user) -> dict:
    data = team.contribution(project)
    if role == "client":
        # The client sees who is on the team, not the internal accounting.
        for m in data["members"]:
            m.update(done_weight=0, open_weight=0, share=0, imbalanced=False, leave_reason="")
        data["members"] = [m for m in data["members"] if m["status"] in {"active", "completed"}]
    mine = (
        Assignment.objects.filter(project=project, programmer__user=user, status="active").exists()
        if role == "programmer"
        else False
    )
    return {
        **data,
        "mode": project.mode,
        "my_role": role,
        "is_lead": role == "programmer" and team.lead_assignment(user, project) is not None,
        "seats": list(project.seats.all()),
        "can_withdraw": mine and project.status in team.LEAVE_STATUSES,
    }


@router.get("/projects/{project_id}/team", response=TeamOut)
def team_view(request, project_id: UUID):
    project, role = _project(request, project_id)
    return _team_out(project, role, request.auth)


@router.post("/projects/{project_id}/withdraw", response=TeamOut)
def withdraw(request, project_id: UUID, payload: LeaveIn):
    project, role = _project(request, project_id)
    mine = Assignment.objects.filter(project=project, programmer__user=request.auth, status="active").first()
    if role != "programmer" or mine is None:
        raise ApiError(403, "forbidden", "الانسحاب لأعضاء الفريق بس.")
    team.leave(mine, request.auth, reason=LeaveReason.WITHDREW, note=payload.note, request=request)
    return _team_out(project, role, request.auth)


def _review_assignment(request, assignment_id: UUID) -> tuple[Assignment, str]:
    a = get_object_or_404(Assignment.objects.select_related("project__reviewer_link"), pk=assignment_id)
    role = services.require_role(request.auth, a.project, "reviewer", "admin")
    return a, role


@review_router.post("/assignments/{assignment_id}/remove", response=TeamOut)
def remove_member(request, assignment_id: UUID, payload: RemoveIn):
    a, role = _review_assignment(request, assignment_id)
    team.leave(a, request.auth, reason=payload.reason, note=payload.note, request=request)
    return _team_out(a.project, role, request.auth)


@review_router.post("/assignments/{assignment_id}/excuse", response=TeamOut)
def excuse_member(request, assignment_id: UUID, payload: LeaveIn):
    a, role = _review_assignment(request, assignment_id)
    team.excuse(a, request.auth, note=payload.note, request=request)
    return _team_out(a.project, role, request.auth)


def _review_seat(request, seat_id: UUID) -> ProjectSeat:
    seat = get_object_or_404(ProjectSeat.objects.select_related("project__reviewer_link"), pk=seat_id)
    services.require_role(request.auth, seat.project, "reviewer", "admin")
    return seat


@review_router.get("/seats/{seat_id}/backups", response=list[BackupOut])
def seat_backups(request, seat_id: UUID):
    return team.backups(_review_seat(request, seat_id))


@review_router.post("/seats/{seat_id}/reopen", response=SeatOut)
def reopen_seat(request, seat_id: UUID):
    return team.reopen_seat(_review_seat(request, seat_id), request.auth, request=request)
