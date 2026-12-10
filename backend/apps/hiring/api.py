from datetime import date, datetime
from typing import Literal
from uuid import UUID

from django.shortcuts import get_object_or_404
from ninja import Router, Schema, Status
from pydantic import Field

from apps.accounts.permissions import RoleAuth, admin_only, authenticated
from apps.core.errors import ApiError
from apps.organizations.models import OrganizationMember
from apps.profiles.api import my_profile
from apps.tracks.models import Track

from . import services
from .models import EngagementRequest, EngagementStatus, Hire, HireStatus

router = Router(tags=["hiring"])
admin_router = Router(tags=["hiring-admin"], auth=admin_only)
client_only = RoleAuth("client")
programmer_only = RoleAuth("programmer")


class CandidateOut(Schema):
    token: str
    label: str
    level: str
    score: float
    breakdown: dict
    projects_completed: int
    avg_rating: float | None
    technologies: list[str]
    track_status: str | None = None
    track_done: int | None = None
    track_total: int | None = None


@router.get("/tracks/{track_id}/candidates", response=list[CandidateOut], auth=client_only)
def track_candidates(request, track_id: UUID, organization_id: UUID):
    m = services.membership(request.auth, organization_id)
    track = get_object_or_404(Track, pk=track_id)
    return services.track_candidates(m.organization, track, request.auth)


@router.get("/candidates", response=list[CandidateOut], auth=client_only)
def search_candidates(
    request,
    organization_id: UUID,
    tech: list[str] | None = None,  # technology slugs
    level: Literal["beginner", "experienced", "trusted"] | None = None,
):
    m = services.membership(request.auth, organization_id)
    from apps.core import ratelimit

    ratelimit.hit(f"candidates:{m.organization_id}", limit=60, window_seconds=3600)
    return services.search(m.organization, request.auth, tech_slugs=tech or [], level=level)


# ---------- engagements ----------


class EngagementIn(Schema):
    organization_id: UUID
    candidate: str = Field(min_length=10, max_length=400)
    kind: Literal["interview", "paid_project", "job_offer"]
    message: str = Field(min_length=20, max_length=3000)
    track_id: UUID | None = None


class ContactOut(Schema):
    full_name: str
    email: str
    public_slug: str
    github_username: str


class EngagementOut(Schema):
    id: UUID
    organization_id: UUID
    organization_name: str
    organization_verified: bool
    candidate_label: str
    contact: ContactOut | None  # only after the programmer accepts
    kind: str
    track_title: str | None
    message: str
    status: str
    expires_at: datetime
    responded_at: datetime | None
    response_note: str
    hire_id: UUID | None
    hire_status: str | None
    created_at: datetime


def _engagement_out(e: EngagementRequest) -> dict:
    p = e.programmer
    hire = getattr(e, "hire", None)
    return {
        "id": e.pk,
        "organization_id": e.organization_id,
        "organization_name": e.organization.name,
        "organization_verified": e.organization.verified,
        "candidate_label": services.label_for(e.organization, p),
        "contact": {
            "full_name": p.user.full_name,
            "email": p.user.email,
            "public_slug": p.public_slug,
            "github_username": p.github_username,
        }
        if e.status == EngagementStatus.ACCEPTED
        else None,
        "kind": e.kind,
        "track_title": e.track.title if e.track else None,
        "message": e.message,
        "status": e.status,
        "expires_at": e.expires_at,
        "responded_at": e.responded_at,
        "response_note": e.response_note,
        "hire_id": hire.pk if hire else None,
        "hire_status": hire.status if hire else None,
        "created_at": e.created_at,
    }


def _engagements():
    return EngagementRequest.objects.select_related("organization", "programmer__user", "track", "hire")


@router.post("/engagements", response={201: EngagementOut}, auth=client_only)
def send_engagement(request, payload: EngagementIn):
    m = services.membership(request.auth, payload.organization_id)
    e = services.send_engagement(
        m,
        payload.candidate,
        kind=payload.kind,
        message=payload.message,
        track_id=payload.track_id,
        request=request,
    )
    return Status(201, _engagement_out(_engagements().get(pk=e.pk)))


@router.get("/me/engagements", response=list[EngagementOut], auth=authenticated)
def my_engagements(request, side: Literal["programmer", "organization"] = "programmer"):
    user = request.auth
    if side == "programmer":
        if not user.is_programmer:
            raise ApiError(403, "forbidden", "ما عندك صلاحية لهذا الإجراء.")
        qs = _engagements().filter(programmer__user=user)
    else:
        if not user.is_client:
            raise ApiError(403, "forbidden", "ما عندك صلاحية لهذا الإجراء.")
        qs = _engagements().filter(organization__memberships__user=user)
    return [_engagement_out(e) for e in qs[:200]]


class RespondIn(Schema):
    note: str = Field(default="", max_length=1000)


def _mine(request, eng_id: UUID) -> EngagementRequest:
    e = _engagements().filter(pk=eng_id, programmer__user=request.auth).first()
    if e is None:
        raise ApiError(404, "not_found", "الطلب غير موجود.")
    return e


@router.post("/engagements/{eng_id}/accept", response=EngagementOut, auth=programmer_only)
def accept(request, eng_id: UUID, payload: RespondIn):
    e = _mine(request, eng_id)
    services.respond(e, my_profile(request.auth), accept=True, note=payload.note, request=request)
    return _engagement_out(_engagements().get(pk=e.pk))


@router.post("/engagements/{eng_id}/decline", response=EngagementOut, auth=programmer_only)
def decline(request, eng_id: UUID, payload: RespondIn):
    e = _mine(request, eng_id)
    services.respond(e, my_profile(request.auth), accept=False, note=payload.note, request=request)
    return _engagement_out(_engagements().get(pk=e.pk))


@router.post("/engagements/{eng_id}/withdraw", response=EngagementOut, auth=client_only)
def withdraw(request, eng_id: UUID):
    e = get_object_or_404(_engagements(), pk=eng_id)
    services.membership(request.auth, e.organization_id)
    services.withdraw(e, request.auth, request=request)
    return _engagement_out(_engagements().get(pk=e.pk))


# ---------- hires ----------


class HireIn(Schema):
    engagement_id: UUID
    start_date: date
    role_title: str = Field(min_length=2, max_length=120)
    currency: Literal["IQD", "USD"] = "IQD"


class HireOut(Schema):
    id: UUID
    organization_id: UUID
    organization_name: str
    programmer_name: str
    source: str
    track_title: str | None
    role_title: str
    level_at_hire: str
    start_date: date
    status: str
    currency: str
    base_fee: int | None
    discount_percent: int
    fee_amount: int | None
    fee_breakdown: dict
    fee_due_at: date | None
    guarantee_ends_at: date | None
    replacement_reason: str
    admin_note: str
    reported_by_programmer: bool
    created_at: datetime


def _hire_out(h: Hire, *, with_fee: bool) -> dict:
    return {
        "id": h.pk,
        "organization_id": h.organization_id,
        "organization_name": h.organization.name,
        "programmer_name": h.programmer.user.full_name,
        "source": h.source,
        "track_title": h.track.title if h.track else None,
        "role_title": h.role_title,
        "level_at_hire": h.level_at_hire,
        "start_date": h.start_date,
        "status": h.status,
        "currency": h.currency,
        # The fee is between the company and the platform.
        "base_fee": h.base_fee if with_fee else None,
        "discount_percent": h.discount_percent if with_fee else 0,
        "fee_amount": h.fee_amount if with_fee else None,
        "fee_breakdown": h.fee_breakdown if with_fee else {},
        "fee_due_at": h.fee_due_at if with_fee else None,
        "guarantee_ends_at": h.guarantee_ends_at,
        "replacement_reason": h.replacement_reason if with_fee else "",
        "admin_note": h.admin_note if with_fee else "",
        "reported_by_programmer": h.reported_by_id == h.programmer.user_id,
        "created_at": h.created_at,
    }


def _hires():
    return Hire.objects.select_related("organization", "programmer__user", "track")


@router.post("/hires", response={201: HireOut}, auth=authenticated)
def report_hire(request, payload: HireIn):
    e = get_object_or_404(_engagements(), pk=payload.engagement_id)
    is_programmer = e.programmer.user_id == request.auth.pk
    if (
        not is_programmer
        and not OrganizationMember.objects.filter(
            organization_id=e.organization_id, user=request.auth
        ).exists()
    ):
        raise ApiError(404, "not_found", "الطلب غير موجود.")
    h = services.report_hire(
        e,
        request.auth,
        start_date=payload.start_date,
        role_title=payload.role_title,
        currency=payload.currency,
        request=request,
    )
    return Status(201, _hire_out(_hires().get(pk=h.pk), with_fee=not is_programmer))


@router.get("/me/hires", response=list[HireOut], auth=authenticated)
def my_hires(request, side: Literal["programmer", "organization"] = "organization"):
    if side == "programmer":
        qs = _hires().filter(programmer__user=request.auth)
        return [_hire_out(h, with_fee=False) for h in qs]
    qs = _hires().filter(organization__memberships__user=request.auth)
    return [_hire_out(h, with_fee=True) for h in qs]


def _org_hire(request, hire_id: UUID) -> Hire:
    h = _hires().filter(pk=hire_id, organization__memberships__user=request.auth).first()
    if h is None:
        raise ApiError(404, "not_found", "التوظيف غير موجود.")
    return h


@router.post("/hires/{hire_id}/confirm", response=HireOut, auth=client_only)
def confirm_hire(request, hire_id: UUID):
    h = _org_hire(request, hire_id)
    if h.status != HireStatus.REPORTED:
        raise ApiError(409, "invalid_transition", "هالتوظيف مو بانتظار التأكيد.")
    services.confirm(h, request.auth, request=request)
    return _hire_out(_hires().get(pk=h.pk), with_fee=True)


class NoteIn(Schema):
    note: str = Field(min_length=20, max_length=3000)


@router.post("/hires/{hire_id}/dispute", response=HireOut, auth=client_only)
def dispute_hire(request, hire_id: UUID, payload: NoteIn):
    h = _org_hire(request, hire_id)
    services.dispute(h, request.auth, payload.note, request=request)
    return _hire_out(_hires().get(pk=h.pk), with_fee=True)


@router.post("/hires/{hire_id}/replacement", response=HireOut, auth=client_only)
def replacement(request, hire_id: UUID, payload: NoteIn):
    h = _org_hire(request, hire_id)
    services.request_replacement(h, request.auth, payload.note, request=request)
    return _hire_out(_hires().get(pk=h.pk), with_fee=True)


# ---------- admin ----------


@admin_router.get("/hires", response=list[HireOut])
def admin_hires(request, status: str | None = None):
    qs = _hires()
    if status:
        qs = qs.filter(status=status)
    return [_hire_out(h, with_fee=True) for h in qs[:200]]


class AdminHireIn(Schema):
    to: Literal["confirmed", "fee_due", "fee_paid", "replaced", "waived"]
    note: str = Field(default="", max_length=1000)


@admin_router.post("/hires/{hire_id}/status", response=HireOut)
def admin_hire_status(request, hire_id: UUID, payload: AdminHireIn):
    h = get_object_or_404(_hires(), pk=hire_id)
    services.admin_set(h, payload.to, request.auth, payload.note, request=request)
    return _hire_out(_hires().get(pk=h.pk), with_fee=True)
