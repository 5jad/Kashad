from datetime import datetime
from typing import Literal
from uuid import UUID

from django.shortcuts import get_object_or_404
from ninja import Router, Schema
from pydantic import Field, HttpUrl

from apps.accounts.permissions import RoleAuth
from apps.core.errors import ApiError
from apps.profiles.api import my_profile

from . import services
from .models import Assessment, AssessmentKind, AttemptStatus

router = Router(tags=["assessments"])
review_router = Router(tags=["review: assessments"], auth=RoleAuth("reviewer", "admin"))
programmer_only = RoleAuth("programmer")


class TaskOut(Schema):
    title: str
    instructions: str
    time_limit_minutes: int
    technologies: list[str]

    @staticmethod
    def resolve_technologies(obj) -> list[str]:
        return [t.slug for t in obj.technologies.all()]


class AttemptOut(Schema):
    id: UUID
    kind: str
    status: str
    started_at: datetime
    deadline_at: datetime
    submitted_at: datetime | None
    answer_text: str
    repo_url: str
    task: TaskOut | None = None  # hidden once the attempt is closed (task bank stays private)
    score: int | None
    passed: bool | None
    feedback: str

    @staticmethod
    def resolve_task(obj):
        return obj.task if obj.status == AttemptStatus.IN_PROGRESS else None


class AssessmentStateOut(Schema):
    kind: str
    passed: bool
    can_start: bool
    reason: str | None
    retry_at: datetime | None
    current: AttemptOut | None
    history: list[AttemptOut]


class StartIn(Schema):
    kind: Literal["entry", "git"]


class SubmitIn(Schema):
    answer_text: str = Field(min_length=1, max_length=20000)
    repo_url: HttpUrl | None = None


def _state(profile, kind: str) -> dict:
    services.expire_overdue(profile.assessments.all())
    attempts = list(profile.assessments.filter(kind=kind).select_related("task").order_by("-started_at"))
    passed = any(a.passed for a in attempts)
    current = next(
        (a for a in attempts if a.status in (AttemptStatus.IN_PROGRESS, AttemptStatus.SUBMITTED)), None
    )
    retry_at = services.retry_available_at(profile, kind)
    reason = None
    if passed:
        reason = "already_passed"
    elif kind == AssessmentKind.GIT and profile.status != "active":
        reason = "entry_required"
    elif current and current.status == AttemptStatus.SUBMITTED:
        reason = "awaiting_grading"
    elif retry_at:
        reason = "retry_later"
    return {
        "kind": kind,
        "passed": passed,
        "can_start": reason is None,
        "reason": reason,
        "retry_at": retry_at,
        "current": current,
        "history": [a for a in attempts if a is not current],
    }


@router.get("/me/assessments/{kind}", response=AssessmentStateOut, auth=programmer_only)
def assessment_state(request, kind: Literal["entry", "git"]):
    return _state(my_profile(request.auth), kind)


@router.post("/me/assessments", response=AttemptOut, auth=programmer_only)
def start_assessment(request, payload: StartIn):
    return services.start(my_profile(request.auth), payload.kind, request=request)


@router.post("/me/assessments/{attempt_id}/submit", response=AttemptOut, auth=programmer_only)
def submit_assessment(request, attempt_id: UUID, payload: SubmitIn):
    attempt = Assessment.objects.filter(pk=attempt_id, programmer__user=request.auth).first()
    if attempt is None:
        raise ApiError(404, "not_found", "المحاولة غير موجودة.")
    return services.submit(
        attempt, answer_text=payload.answer_text, repo_url=str(payload.repo_url or ""), request=request
    )


# --- Review -----------------------------------------------------------------


class ReviewAttemptOut(Schema):
    id: UUID
    kind: str
    status: str
    programmer_name: str
    programmer_slug: str
    task_title: str
    task_technologies: list[str]
    grading_notes: str
    started_at: datetime
    submitted_at: datetime | None
    answer_text: str
    repo_url: str
    score: int | None
    passed: bool | None
    feedback: str

    @staticmethod
    def resolve_programmer_name(obj) -> str:
        return obj.programmer.user.full_name

    @staticmethod
    def resolve_programmer_slug(obj) -> str:
        return obj.programmer.public_slug

    @staticmethod
    def resolve_task_title(obj) -> str:
        return obj.task.title

    @staticmethod
    def resolve_task_technologies(obj) -> list[str]:
        return [t.slug for t in obj.task.technologies.all()]

    @staticmethod
    def resolve_grading_notes(obj) -> str:
        return obj.task.grading_notes


class SkillScoreIn(Schema):
    technology: str
    score: float = Field(ge=0, le=1)


class GradeIn(Schema):
    score: int = Field(ge=0, le=100)
    feedback: str = Field(min_length=10, max_length=5000)
    skills: list[SkillScoreIn] = Field(default_factory=list, max_length=15)


def _review_qs():
    return Assessment.objects.select_related("programmer__user", "task").prefetch_related(
        "task__technologies"
    )


@review_router.get("/assessments", response=list[ReviewAttemptOut])
def review_queue(request, status: Literal["submitted", "graded"] = "submitted"):
    qs = _review_qs().filter(status=status).exclude(programmer__user=request.auth)
    order = "submitted_at" if status == "submitted" else "-graded_at"  # oldest waiting first
    return qs.order_by(order)[:100]


@review_router.get("/assessments/{attempt_id}", response=ReviewAttemptOut)
def review_detail(request, attempt_id: UUID):
    return get_object_or_404(_review_qs().exclude(status=AttemptStatus.IN_PROGRESS), pk=attempt_id)


@review_router.post("/assessments/{attempt_id}/grade", response=ReviewAttemptOut)
def grade_assessment(request, attempt_id: UUID, payload: GradeIn):
    attempt = get_object_or_404(_review_qs(), pk=attempt_id)
    skills = {s.technology: s.score for s in payload.skills}
    return services.grade(
        attempt,
        reviewer=request.auth,
        score=payload.score,
        feedback=payload.feedback,
        skills=skills,
        request=request,
    )
