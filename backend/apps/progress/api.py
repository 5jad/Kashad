from datetime import date, datetime, timedelta
from uuid import UUID

from django.shortcuts import get_object_or_404
from ninja import Router, Schema
from pydantic import Field

from apps.accounts.permissions import authenticated
from apps.core.errors import ApiError
from apps.execution.services import require_role
from apps.profiles.models import ProgrammerProfile
from apps.projects.models import Origin, Project, ProjectStatus

from . import services
from .models import Certificate, PointsEntry, Rating, RatingDirection

router = Router(tags=["progress"], auth=authenticated)
public_router = Router(tags=["certificates"], auth=None)


def _programmer(user) -> ProgrammerProfile:
    profile = ProgrammerProfile.objects.filter(user=user).first()
    if profile is None:
        raise ApiError(403, "not_programmer", "هذي الصفحة للمبرمجين.")
    return profile


# ---------- closing a project ----------


class RatingIn(Schema):
    quality: int = Field(ge=1, le=5)
    timeliness: int = Field(ge=1, le=5)
    comment: str = Field(default="", max_length=2000)


class CertificateOut(Schema):
    verification_code: str
    kind: str
    programmer_name: str
    public_title: str
    role_title: str
    category: str
    difficulty: str
    technologies: list[str]
    reviewer_name: str
    reviewer_rating: int | None
    points: int
    completed_on: date
    issued_at: datetime
    revoked: bool

    @staticmethod
    def resolve_revoked(obj) -> bool:
        return obj.revoked_at is not None


class ClosingOut(Schema):
    status: str
    my_role: str
    delivered_at: datetime | None
    accept_deadline: datetime | None
    warranty_ends_at: datetime | None
    closed_at: datetime | None
    ownership_transferred_at: datetime | None
    can_accept: bool
    can_rate_client: bool
    client_rating: int | None  # what the client gave (quality)
    my_certificate: CertificateOut | None


def _closing(project: Project, user) -> dict:
    role = require_role(user, project, "admin", "reviewer", "programmer", "client")
    accept_deadline = None
    if project.delivered_at and project.status == ProjectStatus.DELIVERED:
        accept_deadline = project.delivered_at + timedelta(days=services._days("ACCEPT_DAYS", 7))
    given = Rating.objects.filter(project=project, direction=RatingDirection.CLIENT_TO_PROGRAMMER).first()
    can_rate_client = (
        role == "programmer"
        and project.origin == Origin.CLIENT
        and project.status in {"delivered", "rated", "warranty", "closed"}
        and not Rating.objects.filter(
            project=project, rater=user, direction=RatingDirection.PROGRAMMER_TO_CLIENT
        ).exists()
    )
    cert = Certificate.objects.filter(project=project, programmer__user=user).first()
    return {
        "status": project.status,
        "my_role": role,
        "delivered_at": project.delivered_at,
        "accept_deadline": accept_deadline,
        "warranty_ends_at": project.warranty_ends_at,
        "closed_at": project.closed_at,
        "ownership_transferred_at": project.ownership_transferred_at,
        "can_accept": role == "client" and project.status == ProjectStatus.DELIVERED,
        "can_rate_client": can_rate_client,
        "client_rating": given.quality if given else None,
        "my_certificate": cert,
    }


@router.get("/projects/{project_id}/closing", response=ClosingOut)
def closing(request, project_id: UUID):
    return _closing(get_object_or_404(Project, pk=project_id), request.user)


@router.post("/projects/{project_id}/accept", response=ClosingOut)
def accept(request, project_id: UUID, payload: RatingIn):
    project = get_object_or_404(Project, pk=project_id)
    require_role(request.user, project, "client")
    services.accept(project, request.user, **payload.dict(), request=request)
    project.refresh_from_db()
    return _closing(project, request.user)


@router.post("/projects/{project_id}/rate-client", response=ClosingOut)
def rate_client(request, project_id: UUID, payload: RatingIn):
    project = get_object_or_404(Project, pk=project_id)
    require_role(request.user, project, "programmer")
    services.rate_client(project, request.user, **payload.dict())
    return _closing(project, request.user)


# ---------- my progress ----------


class PointsEntryOut(Schema):
    id: UUID
    kind: str
    points: int
    project_title: str | None
    breakdown: dict
    note: str
    created_at: datetime

    @staticmethod
    def resolve_project_title(obj) -> str | None:
        return services.public_title(obj.project) if obj.project else None


class RequirementOut(Schema):
    key: str
    needed: float
    have: float | None
    met: bool


class LevelChangeOut(Schema):
    from_level: str
    to_level: str
    created_at: datetime


class ProgressOut(Schema):
    level: str
    total_points: int
    stats: dict
    next_level: str | None
    requirements: list[RequirementOut]
    history: list[LevelChangeOut]
    entries: list[PointsEntryOut]
    certificates: list[CertificateOut]


@router.get("/me/progress", response=ProgressOut)
def my_progress(request):
    profile = _programmer(request.user)
    stats = services.level_stats(profile)
    target = services.NEXT_LEVEL.get(profile.level)
    return {
        "level": profile.level,
        "total_points": profile.total_points,
        "stats": stats,
        "next_level": target,
        "requirements": services.requirements_for(target, stats) if target else [],
        "history": profile.level_changes.all()[:20],
        "entries": PointsEntry.objects.filter(programmer=profile).select_related("project__organization")[
            :100
        ],
        "certificates": profile.certificates.all(),
    }


# ---------- public verification ----------


class VerifyOut(CertificateOut):
    revoked_reason: str
    profile_slug: str | None

    @staticmethod
    def resolve_revoked_reason(obj) -> str:
        return obj.revoked_reason if obj.revoked_at else ""

    @staticmethod
    def resolve_profile_slug(obj) -> str | None:
        return obj.programmer.public_slug if obj.programmer.is_public else None


@public_router.get("/verify/{code}", response=VerifyOut)
def verify(request, code: str):
    cert = (
        Certificate.objects.select_related("programmer")
        .filter(verification_code=code.strip().upper())
        .first()
    )
    if cert is None:
        raise ApiError(404, "not_found", "ماكو شهادة بهالرمز.")
    return cert
