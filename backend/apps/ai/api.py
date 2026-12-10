from datetime import datetime
from typing import Literal
from uuid import UUID

from django.http import StreamingHttpResponse
from django.shortcuts import get_object_or_404
from ninja import Router, Schema
from pydantic import Field

from apps.accounts.permissions import RoleAuth, authenticated
from apps.core.errors import ApiError
from apps.execution import services as execution
from apps.execution import team
from apps.execution.models import Milestone, Task
from apps.projects.models import Project

from . import client as ai
from . import pricing, services
from .models import AIPreReview, PreReviewStatus

router = Router(tags=["ai"], auth=authenticated)


class StatusOut(Schema):
    enabled: bool


class PreReviewOut(Schema):
    id: UUID
    round: int
    pr_url: str
    status: str
    summary: str
    verdict: str
    findings: list[dict]
    severity_max: str
    skipped_files: list[str]
    error: str
    created_at: datetime


class DraftIn(Schema):
    milestone_id: UUID
    notes: str = Field(default="", max_length=3000)


class DraftTaskOut(Schema):
    title: str
    description: str
    priority: str
    weight: int
    seat: str


class DraftOut(Schema):
    tasks: list[DraftTaskOut]
    notes: str


class AskIn(Schema):
    message: str = Field(min_length=2, max_length=6000)


class ChatMessageOut(Schema):
    role: str
    body: str
    created_at: datetime


class AssistantOut(Schema):
    enabled: bool
    limit: int
    used: int
    left: int
    messages: list[ChatMessageOut]


@router.get("/ai/status", response=StatusOut)
def status(request):
    return {"enabled": ai.enabled()}


def _task(request, task_id: UUID) -> tuple[Task, str]:
    task = get_object_or_404(Task.objects.select_related("project", "milestone"), pk=task_id)
    role = execution.require_role(request.auth, task.project, "programmer", "reviewer", "admin", "client")
    if role == "client":
        raise ApiError(403, "forbidden", "هالأدوات لفريق العمل والمشرف.")
    return task, role


@router.get("/tasks/{task_id}/ai-reviews", response=list[PreReviewOut])
def pre_reviews(request, task_id: UUID):
    task, _ = _task(request, task_id)
    return list(task.ai_reviews.all()[:10])


@router.post("/tasks/{task_id}/ai-reviews/retry", response=PreReviewOut)
def retry_pre_review(request, task_id: UUID):
    task, role = _task(request, task_id)
    if role not in {"reviewer", "admin"} and not execution.is_assignee(request.auth, task):
        raise ApiError(403, "forbidden", "ما تكدر تعيد التحليل.")
    latest = task.ai_reviews.first()
    if latest is None or latest.status != PreReviewStatus.FAILED or task.status != "in_review":
        raise ApiError(409, "not_retryable", "ماكو تحليل فاشل تعيده.")
    AIPreReview.objects.filter(pk=latest.pk).update(status=PreReviewStatus.PENDING, error="")
    from .tasks import pre_review

    pre_review.delay(str(latest.pk))
    latest.refresh_from_db()
    return latest


@router.post("/projects/{project_id}/tasks/ai-draft", response=DraftOut)
def ai_draft(request, project_id: UUID, payload: DraftIn):
    project = get_object_or_404(Project, pk=project_id)
    role = execution.require_role(request.auth, project, "programmer", "reviewer", "admin", "client")
    if not team.can_plan(request.auth, project, role):
        raise ApiError(403, "forbidden", "المسودة للمشرف وقائد الفريق.")
    milestone = get_object_or_404(Milestone, pk=payload.milestone_id, project=project)
    return services.draft_tasks(project, milestone, request.auth, payload.notes.strip())


class PriceHintIn(Schema):
    currency: Literal["IQD", "USD"]
    difficulty: Literal["beginner", "intermediate"]
    mode: Literal["solo", "team"]
    expected_duration_days: int = Field(ge=1, le=365)
    seats: int = Field(ge=1, le=10)
    technologies: list[str] = Field(default=[], max_length=20)
    title: str = Field(min_length=3, max_length=150)
    summary: str = Field(default="", max_length=300)
    description: str = Field(min_length=20, max_length=10000)


class PriceHintOut(Schema):
    currency: str
    floor: int
    low: int
    suggested: int
    high: int
    reasoning: str


@router.post("/ai/price-suggestion", response=PriceHintOut, auth=RoleAuth("client"))
def price_suggestion(request, payload: PriceHintIn):
    return pricing.suggest(
        request.auth,
        currency=payload.currency,
        difficulty=payload.difficulty,
        mode=payload.mode,
        days=payload.expected_duration_days,
        seats=payload.seats,
        techs=[t[:40] for t in payload.technologies],
        title=payload.title,
        summary=payload.summary,
        description=payload.description,
    )


def _assistant_task(request, task_id: UUID) -> Task:
    task, role = _task(request, task_id)
    if role != "programmer" or not execution.is_assignee(request.auth, task):
        raise ApiError(403, "forbidden", "المساعد للمبرمج المكلّف بالتاسك.")
    return task


@router.get("/tasks/{task_id}/assistant", response=AssistantOut)
def assistant_history(request, task_id: UUID):
    task = _assistant_task(request, task_id)
    msgs = task.assistant_messages.filter(user=request.auth)
    return {"enabled": ai.enabled(), **services.assistant_quota(request.auth), "messages": list(msgs)}


@router.post("/tasks/{task_id}/assistant")
def assistant_ask(request, task_id: UUID, payload: AskIn):
    task = _assistant_task(request, task_id)
    stream = services.ask(task, request.auth, payload.message.strip())
    response = StreamingHttpResponse(stream, content_type="text/plain; charset=utf-8")
    response["Cache-Control"] = "no-cache"
    response["X-Accel-Buffering"] = "no"  # let proxies pass chunks through as they come
    return response
