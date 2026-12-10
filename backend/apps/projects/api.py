from datetime import datetime
from typing import Literal
from uuid import UUID

from django.db.models import Count, Prefetch, Q
from django.shortcuts import get_object_or_404
from ninja import Router, Schema, Status
from pydantic import Field

from apps.accounts.models import User
from apps.accounts.permissions import RoleAuth, admin_only
from apps.catalog.models import Technology
from apps.core.audit import audit
from apps.core.errors import ApiError
from apps.core.money import split_price
from apps.organizations.models import OrganizationMember
from apps.payments.priority import in_window
from apps.profiles.api import my_profile
from apps.profiles.models import ProgrammerProfile

from . import services
from .models import (
    EDITABLE_STATUSES,
    PUBLIC_STATUSES,
    Application,
    Assignment,
    Category,
    Origin,
    Project,
    ProjectSeat,
    ProjectStatus,
    SeatStatus,
)

router = Router(tags=["projects"])
review_router = Router(tags=["review: projects"], auth=RoleAuth("reviewer", "admin"))
admin_router = Router(tags=["admin: projects"], auth=admin_only)
client_or_admin = RoleAuth("client", "admin")
programmer_only = RoleAuth("programmer")


# ---------- schemas ----------


class TechOut(Schema):
    slug: str
    name: str


class PriceOut(Schema):
    currency: str
    total: int
    programmers: int
    reviewer: int
    platform: int
    quality_pool: int


class SeatOut(Schema):
    id: UUID
    role_title: str
    is_lead: bool
    required_level: str
    weight_percent: int
    amount: int | None
    description: str
    status: str
    technologies: list[TechOut]
    my_application: str | None = None
    blocked_reasons: list[str] | None = None


class ProjectCardOut(Schema):
    id: UUID
    title: str
    summary: str
    category: str
    origin: str
    mode: str
    difficulty: str
    required_level: str
    expected_duration_days: int
    status: str
    technologies: list[TechOut]
    price: PriceOut | None
    organization_name: str | None
    organization_verified: bool
    seats_total: int
    seats_open: int
    published_at: datetime | None
    priority_until: datetime | None = None


class PriorityOut(Schema):
    requested: bool
    fee: int | None
    paid: bool
    queued_at: datetime | None
    window_ends_at: datetime | None


class ReviewNoteOut(Schema):
    decision: str
    note: str
    created_at: datetime


class ProjectDetailOut(ProjectCardOut):
    description: str
    requirements: str
    disclaimer_text: str
    confidential: bool
    seats: list[SeatOut]
    can_manage: bool = False
    can_review: bool = False
    organization_id: UUID | None = None
    review_notes: list[ReviewNoteOut] = []
    reviewer_name: str | None = None
    priority: PriorityOut | None = None


class ProjectIn(Schema):
    organization_id: UUID | None = None
    category: Literal["training", "free", "paid"]
    title: str = Field(min_length=5, max_length=150)
    summary: str = Field(min_length=10, max_length=300)
    description: str = Field(default="", max_length=10000)
    requirements: str = Field(default="", max_length=5000)
    technologies: list[str] = Field(default_factory=list, max_length=12)
    difficulty: Literal["beginner", "intermediate"] = "beginner"
    required_level: Literal["beginner", "experienced", "trusted"] = "beginner"
    mode: Literal["solo", "team"] = "solo"
    expected_duration_days: int = Field(ge=1, le=180)
    price_amount: int | None = Field(default=None, gt=0, le=10**12)
    currency: Literal["IQD", "USD"] | None = None
    confidential: bool = False


class ProjectUpdateIn(Schema):
    title: str | None = Field(default=None, min_length=5, max_length=150)
    summary: str | None = Field(default=None, min_length=10, max_length=300)
    description: str | None = Field(default=None, max_length=10000)
    requirements: str | None = Field(default=None, max_length=5000)
    technologies: list[str] | None = Field(default=None, max_length=12)
    difficulty: Literal["beginner", "intermediate"] | None = None
    required_level: Literal["beginner", "experienced", "trusted"] | None = None
    mode: Literal["solo", "team"] | None = None
    expected_duration_days: int | None = Field(default=None, ge=1, le=180)
    price_amount: int | None = Field(default=None, gt=0, le=10**12)
    currency: Literal["IQD", "USD"] | None = None
    confidential: bool | None = None


class SeatIn(Schema):
    role_title: str = Field(min_length=2, max_length=80)
    weight_percent: int = Field(ge=1, le=100)
    is_lead: bool = False
    required_level: Literal["beginner", "experienced", "trusted"] = "beginner"
    technologies: list[str] = Field(default_factory=list, max_length=12)
    description: str = Field(default="", max_length=3000)


class DecisionIn(Schema):
    decision: Literal["approved", "changes_requested", "rejected"]
    note: str = Field(default="", max_length=3000)
    reviewer_id: UUID | None = None


class ApplyIn(Schema):
    motivation: str = Field(default="", max_length=2000)
    accept_nda: bool = False


class ApplicationOut(Schema):
    id: UUID
    status: str
    project_id: UUID
    project_title: str
    project_status: str
    seat_id: UUID
    seat_title: str
    motivation: str
    created_at: datetime
    decided_at: datetime | None


class ApplicantOut(Schema):
    id: UUID
    status: str
    seat_id: UUID
    programmer_name: str
    programmer_slug: str
    programmer_level: str
    completed_projects: int
    motivation: str
    ranking_score: float | None
    ranking_breakdown: dict
    blocked_reasons: list[str]
    created_at: datetime


class AssignmentOut(Schema):
    id: UUID
    project_id: UUID
    project_title: str
    project_status: str
    seat_title: str
    role: str
    status: str
    joined_at: datetime


class RejectIn(Schema):
    note: str = Field(default="", max_length=500)


class ReviewerOut(Schema):
    id: UUID
    full_name: str
    email: str


# ---------- helpers ----------


def _qs():
    return (
        Project.objects.select_related("organization", "reviewer_link__reviewer")
        .prefetch_related(
            "technologies",
            Prefetch("seats", queryset=ProjectSeat.objects.prefetch_related("technologies")),
        )
        .annotate(
            seats_total=Count("seats", distinct=True),
            seats_open=Count("seats", filter=Q(seats__status=SeatStatus.OPEN), distinct=True),
        )
    )


def _user(request):
    user = getattr(request, "auth", None) or request.user
    return user if user.is_authenticated and user.is_active else None


def _member_org_ids(user) -> set:
    if user is None:
        return set()
    return set(OrganizationMember.objects.filter(user=user).values_list("organization_id", flat=True))


def _can_manage(user, project: Project) -> bool:
    if user is None:
        return False
    if user.is_staff:
        return True
    return project.organization_id is not None and project.organization_id in _member_org_ids(user)


def _price(project: Project) -> dict | None:
    if project.category != Category.PAID or not project.price_amount:
        return None
    seats = list(project.seats.all())
    parts = split_price(project.price_amount, [s.weight_percent for s in seats] or [100])
    parts.pop("seats")
    return {"currency": project.currency, **parts}


def _techs(objs) -> list[dict]:
    return [{"slug": t.slug, "name": t.name} for t in objs]


def _card(p: Project, *, hide_org: bool) -> dict:
    org = p.organization
    return {
        "id": p.id,
        "title": p.title,
        "summary": p.summary,
        "category": p.category,
        "origin": p.origin,
        "mode": p.mode,
        "difficulty": p.difficulty,
        "required_level": p.required_level,
        "expected_duration_days": p.expected_duration_days,
        "status": p.status,
        "technologies": _techs(p.technologies.all()),
        "price": _price(p),
        "organization_name": None if (hide_org or org is None) else org.name,
        "organization_verified": bool(org and org.verified and not hide_org),
        "seats_total": getattr(p, "seats_total", 0),
        "seats_open": getattr(p, "seats_open", 0),
        "published_at": p.published_at,
        "priority_until": p.priority_window_ends_at if in_window(p) else None,
    }


def _detail(request, project: Project) -> dict:
    user = _user(request)
    manage = _can_manage(user, project)
    review = bool(user and services.can_review(user, project))
    insider = manage or review
    if project.status not in PUBLIC_STATUSES and not insider:
        raise ApiError(404, "not_found", "المشروع غير موجود.")
    hide = project.confidential and not insider
    data = _card(project, hide_org=hide)

    profile = None
    mine: dict = {}
    if user is not None and user.is_programmer:
        profile = ProgrammerProfile.objects.filter(user=user).first()
        if profile:
            mine = dict(
                Application.objects.filter(project=project, programmer=profile)
                .order_by("created_at")
                .values_list("seat_id", "status")
            )
    seats = []
    for s in project.seats.all():
        seats.append(
            {
                "id": s.id,
                "role_title": s.role_title,
                "is_lead": s.is_lead,
                "required_level": s.required_level,
                "weight_percent": s.weight_percent,
                "amount": s.amount,
                "description": s.description,
                "status": s.status,
                "technologies": _techs(s.technologies.all()),
                "my_application": mine.get(s.id),
                "blocked_reasons": services.can_apply(profile, s) if profile else None,
            }
        )
    link = getattr(project, "reviewer_link", None)
    data.update(
        description=project.description if (user or not project.confidential) else "",
        requirements=project.requirements if (user or not project.confidential) else "",
        disclaimer_text=project.disclaimer_text,
        confidential=project.confidential,
        seats=seats,
        can_manage=manage,
        can_review=review,
        organization_id=project.organization_id if manage else None,
        priority=(
            {
                "requested": project.priority_requested,
                "fee": project.priority_fee_amount,
                "paid": project.priority_fee_paid,
                "queued_at": project.priority_queued_at,
                "window_ends_at": project.priority_window_ends_at,
            }
            if insider and project.category == Category.PAID
            else None
        ),
        review_notes=list(project.review_notes.all()) if manage else [],
        reviewer_name=link.reviewer.full_name if (link and insider) else None,
    )
    return data


def _set_techs(project: Project, slugs: list[str]) -> None:
    techs = list(Technology.objects.filter(slug__in=set(slugs), is_active=True))
    if unknown := set(slugs) - {t.slug for t in techs}:
        raise ApiError(422, "unknown_technology", "تقنية غير معروفة.", {"unknown": sorted(unknown)})
    project.technologies.set(techs)


def _clean_money(project: Project) -> None:
    if project.category != Category.PAID:
        project.price_amount, project.currency = None, ""
    elif not project.price_amount or not project.currency:
        raise ApiError(
            422, "price_required", "المشروع المدفوع يحتاج سعر وعملة.", {"fields": {"price_amount": "مطلوب"}}
        )


def _managed(request, project_id: UUID) -> Project:
    project = get_object_or_404(_qs(), pk=project_id)
    if not _can_manage(request.auth, project):
        raise ApiError(404, "not_found", "المشروع غير موجود.")
    return project


# ---------- public ----------


@router.get("/projects", response=list[ProjectCardOut], auth=None)
def browse(
    request,
    category: Literal["training", "free", "paid"] | None = None,
    difficulty: Literal["beginner", "intermediate"] | None = None,
    mode: Literal["solo", "team"] | None = None,
    tech: str | None = None,
    q: str | None = None,
):
    # A project already underway shows up again while one of its seats is reopened for a backup.
    qs = _qs().filter(
        Q(status__in=[ProjectStatus.OPEN, ProjectStatus.SELECTING])
        | Q(status=ProjectStatus.IN_PROGRESS, seats__status="open")
    )
    if category:
        qs = qs.filter(category=category)
    if difficulty:
        qs = qs.filter(difficulty=difficulty)
    if mode:
        qs = qs.filter(mode=mode)
    if tech:
        qs = qs.filter(technologies__slug=tech)
    if q:
        qs = qs.filter(Q(title__icontains=q[:100]) | Q(summary__icontains=q[:100]))
    return [_card(p, hide_org=p.confidential) for p in qs.distinct()[:100]]


@router.get("/projects/{project_id}", response=ProjectDetailOut, auth=None)
def detail(request, project_id: UUID):
    return _detail(request, get_object_or_404(_qs(), pk=project_id))


# ---------- client ----------


@router.get("/client/projects", response=list[ProjectCardOut], auth=client_or_admin)
def my_client_projects(request):
    qs = _qs().filter(organization_id__in=_member_org_ids(request.auth))
    return [_card(p, hide_org=False) for p in qs.order_by("-created_at")[:200]]


@router.post("/projects", response={201: ProjectDetailOut}, auth=client_or_admin)
def create_project(request, payload: ProjectIn):
    user = request.auth
    data = payload.dict(exclude={"technologies", "organization_id"})
    if payload.category == Category.TRAINING:
        # Training projects come from the platform itself.
        if not user.is_staff:
            raise ApiError(403, "forbidden", "المشاريع التدريبية تنشئها المنصة فقط.")
        org, origin = None, Origin.PLATFORM
    else:
        if payload.organization_id is None:
            raise ApiError(422, "organization_required", "اختار المنظمة اللي تنشر باسمها.")
        if payload.organization_id not in _member_org_ids(user):
            raise ApiError(404, "not_found", "المنظمة غير موجودة.")
        org, origin = payload.organization_id, Origin.CLIENT
    data["currency"] = data["currency"] or ""
    project = Project(**data, organization_id=org, origin=origin, created_by=user)
    _clean_money(project)
    project.full_clean(exclude=["technologies"])
    project.save()
    _set_techs(project, payload.technologies)
    audit("project.create", actor=user, target=project, request=request)
    return Status(201, _detail(request, get_object_or_404(_qs(), pk=project.pk)))


@router.patch("/projects/{project_id}", response=ProjectDetailOut, auth=client_or_admin)
def update_project(request, project_id: UUID, payload: ProjectUpdateIn):
    project = _managed(request, project_id)
    if project.status not in EDITABLE_STATUSES:
        raise ApiError(409, "not_editable", "المشروع ما يتعدل بعد الإرسال للمراجعة.")
    changes = payload.dict(exclude_unset=True, exclude={"technologies"})
    for field, value in changes.items():
        setattr(project, field, "" if (field == "currency" and value is None) else value)
    _clean_money(project)
    project.full_clean(exclude=["technologies"])
    project.save()
    if payload.technologies is not None:
        _set_techs(project, payload.technologies)
    audit(
        "project.update",
        actor=request.auth,
        target=project,
        data={"fields": sorted(changes)},
        request=request,
    )
    return _detail(request, get_object_or_404(_qs(), pk=project.pk))


@router.delete("/projects/{project_id}", response={204: None}, auth=client_or_admin)
def delete_draft(request, project_id: UUID):
    project = _managed(request, project_id)
    if project.status != ProjectStatus.DRAFT:
        raise ApiError(409, "not_draft", "بس المسودة تنحذف.")
    audit(
        "project.delete", actor=request.auth, target=project, data={"title": project.title}, request=request
    )
    project.delete()
    return Status(204, None)


@router.post("/projects/{project_id}/submit", response=ProjectDetailOut, auth=client_or_admin)
def submit_project(request, project_id: UUID):
    project = _managed(request, project_id)
    services.submit_for_review(project, request.auth)
    audit("project.submit", actor=request.auth, target=project, request=request)
    return _detail(request, get_object_or_404(_qs(), pk=project.pk))


# ---------- programmer ----------


@router.post("/seats/{seat_id}/applications", response={201: ApplicationOut}, auth=programmer_only)
def apply_to_seat(request, seat_id: UUID, payload: ApplyIn):
    seat = get_object_or_404(ProjectSeat.objects.select_related("project"), pk=seat_id)
    if seat.project.status not in PUBLIC_STATUSES:
        raise ApiError(404, "not_found", "المقعد غير موجود.")
    app = services.apply(
        my_profile(request.auth),
        seat,
        motivation=payload.motivation,
        accept_nda=payload.accept_nda,
        request=request,
    )
    return Status(201, _application(app))


def _application(app: Application) -> dict:
    return {
        "id": app.id,
        "status": app.status,
        "project_id": app.project_id,
        "project_title": app.project.title,
        "project_status": app.project.status,
        "seat_id": app.seat_id,
        "seat_title": app.seat.role_title,
        "motivation": app.motivation,
        "created_at": app.created_at,
        "decided_at": app.decided_at,
    }


@router.delete("/applications/{app_id}", response=ApplicationOut, auth=programmer_only)
def withdraw_application(request, app_id: UUID):
    app = get_object_or_404(
        Application.objects.select_related("project", "seat"), pk=app_id, programmer__user=request.auth
    )
    return _application(services.withdraw(app, request.auth, request=request))


@router.get("/me/applications", response=list[ApplicationOut], auth=programmer_only)
def my_applications(request):
    qs = Application.objects.select_related("project", "seat").filter(programmer__user=request.auth)
    return [_application(a) for a in qs[:200]]


@router.get("/me/assignments", response=list[AssignmentOut], auth=programmer_only)
def my_assignments(request):
    qs = Assignment.objects.select_related("project", "seat").filter(programmer__user=request.auth)
    return [
        {
            "id": a.id,
            "project_id": a.project_id,
            "project_title": a.project.title,
            "project_status": a.project.status,
            "seat_title": a.seat.role_title,
            "role": a.role,
            "status": a.status,
            "joined_at": a.joined_at,
        }
        for a in qs.order_by("-joined_at")
    ]


# ---------- reviewer ----------


@review_router.get("/projects", response=list[ProjectCardOut])
def review_projects(request):
    qs = _qs().exclude(status__in=[ProjectStatus.DRAFT, ProjectStatus.PENDING_REVIEW])
    if not request.auth.is_staff:
        qs = qs.filter(reviewer_link__reviewer=request.auth)
    else:
        qs = qs.filter(reviewer_link__isnull=False)
    return [_card(p, hide_org=False) for p in qs.order_by("-published_at")[:200]]


def _reviewable(request, project_id: UUID) -> Project:
    project = get_object_or_404(_qs(), pk=project_id)
    if not services.can_review(request.auth, project):
        raise ApiError(404, "not_found", "المشروع غير موجود.")
    return project


@review_router.get("/projects/{project_id}/applications", response=list[ApplicantOut])
def applicants(request, project_id: UUID):
    project = _reviewable(request, project_id)
    apps = list(
        project.applications.select_related("programmer__user", "seat", "project")
        .prefetch_related("seat__technologies")
        .exclude(status="withdrawn")
    )
    services.refresh_ranking(apps)
    apps.sort(key=lambda a: (a.status != "accepted", -(a.ranking_score or 0)))
    return [
        {
            "id": a.id,
            "status": a.status,
            "seat_id": a.seat_id,
            "programmer_name": a.programmer.user.full_name,
            "programmer_slug": a.programmer.public_slug,
            "programmer_level": a.programmer.level,
            "completed_projects": services.completed_projects(a.programmer),
            "motivation": a.motivation,
            "ranking_score": a.ranking_score,
            "ranking_breakdown": a.ranking_breakdown,
            "blocked_reasons": (
                services.can_apply(a.programmer, a.seat, for_selection=True)
                if a.status in {"submitted", "shortlisted"}
                else []
            ),
            "created_at": a.created_at,
        }
        for a in apps
    ]


def _review_app(request, app_id: UUID) -> Application:
    app = get_object_or_404(Application.objects.select_related("project", "seat", "programmer"), pk=app_id)
    if not services.can_review(request.auth, app.project):
        raise ApiError(404, "not_found", "التقديم غير موجود.")
    return app


@review_router.post("/applications/{app_id}/select", response=ApplicationOut)
def select_application(request, app_id: UUID):
    app = _review_app(request, app_id)
    services.select(app, request.auth, request=request)
    app.refresh_from_db()
    app.project.refresh_from_db()
    return _application(app)


@review_router.post("/applications/{app_id}/reject", response=ApplicationOut)
def reject_application(request, app_id: UUID, payload: RejectIn):
    app = _review_app(request, app_id)
    return _application(services.reject(app, request.auth, payload.note, request=request))


# ---------- admin ----------


@admin_router.get("/projects", response=list[ProjectCardOut])
def admin_projects(request, status: str = ProjectStatus.PENDING_REVIEW):
    qs = _qs().filter(status=status).order_by("submitted_at", "created_at")
    return [_card(p, hide_org=False) for p in qs[:200]]


@admin_router.put("/projects/{project_id}/seats", response=ProjectDetailOut)
def admin_set_seats(request, project_id: UUID, payload: list[SeatIn]):
    project = get_object_or_404(_qs(), pk=project_id)
    specs = [services.SeatSpec(**s.dict()) for s in payload]
    services.set_seats(project, specs, request.auth, request=request)
    return _detail(request, get_object_or_404(_qs(), pk=project.pk))


@admin_router.post("/projects/{project_id}/decision", response=ProjectDetailOut)
def admin_decide(request, project_id: UUID, payload: DecisionIn):
    project = get_object_or_404(_qs(), pk=project_id)
    reviewer = User.objects.filter(pk=payload.reviewer_id).first() if payload.reviewer_id else None
    services.decide(
        project,
        actor=request.auth,
        decision=payload.decision,
        note=payload.note,
        reviewer=reviewer,
        request=request,
    )
    return _detail(request, get_object_or_404(_qs(), pk=project.pk))


@admin_router.get("/reviewers", response=list[ReviewerOut])
def admin_reviewers(request):
    return User.objects.filter(is_reviewer=True, is_active=True).order_by("full_name")
