from datetime import datetime
from typing import Literal
from uuid import UUID

from django.shortcuts import get_object_or_404
from ninja import Router, Schema, Status
from pydantic import Field

from apps.accounts.permissions import RoleAuth, admin_only, authenticated
from apps.catalog.models import Technology
from apps.core.audit import audit
from apps.core.errors import ApiError
from apps.hiring.services import membership
from apps.profiles.api import my_profile
from apps.projects.models import Assignment, Project

from . import services
from .models import SkillRequest, Track, TrackEnrollment, TrackStatus

router = Router(tags=["tracks"])
admin_router = Router(tags=["tracks-admin"], auth=admin_only)
client_only = RoleAuth("client")
programmer_only = RoleAuth("programmer")

Level = Literal["beginner", "experienced", "trusted"]


class SkillRequestIn(Schema):
    organization_id: UUID
    technologies: list[str] = Field(min_length=1, max_length=8)  # slugs
    role_title: str = Field(min_length=3, max_length=120)
    target_level: Level = "beginner"
    expected_hires: int = Field(ge=1, le=50)
    timeframe_weeks: int = Field(ge=2, le=52)
    scenarios: str = Field(default="", max_length=5000)


class SkillRequestOut(Schema):
    id: UUID
    organization_id: UUID
    organization_name: str
    technologies: list[str]
    role_title: str
    target_level: str
    expected_hires: int
    timeframe_weeks: int
    scenarios: str
    contact_name: str
    status: str
    admin_note: str
    track_id: UUID | None
    track_title: str | None
    created_at: datetime


def _request_out(r: SkillRequest) -> dict:
    return {
        "id": r.pk,
        "organization_id": r.organization_id,
        "organization_name": r.organization.name,
        "technologies": [t.name for t in r.technologies.all()],
        "role_title": r.role_title,
        "target_level": r.target_level,
        "expected_hires": r.expected_hires,
        "timeframe_weeks": r.timeframe_weeks,
        "scenarios": r.scenarios,
        "contact_name": r.contact_person.full_name,
        "status": r.status,
        "admin_note": r.admin_note,
        "track_id": r.track_id,
        "track_title": r.track.title if r.track else None,
        "created_at": r.created_at,
    }


def _requests_qs():
    return SkillRequest.objects.select_related("organization", "contact_person", "track").prefetch_related(
        "technologies"
    )


@router.post("/skill-requests", response={201: SkillRequestOut}, auth=client_only)
def create_skill_request(request, payload: SkillRequestIn):
    m = membership(request.auth, payload.organization_id)
    techs = list(Technology.objects.filter(slug__in=payload.technologies, is_active=True))
    if len(techs) != len(set(payload.technologies)):
        raise ApiError(422, "unknown_technology", "تقنية غير معروفة.")
    r = SkillRequest.objects.create(
        organization=m.organization,
        role_title=payload.role_title,
        target_level=payload.target_level,
        expected_hires=payload.expected_hires,
        timeframe_weeks=payload.timeframe_weeks,
        scenarios=payload.scenarios,
        contact_person=request.auth,
    )
    r.technologies.set(techs)
    audit("skill_request.create", actor=request.auth, target=r, request=request)
    from apps.notifications.events import admins
    from apps.notifications.services import notify

    notify(
        admins(), "skill_request_new", f"طلب مهارة جديد: {r.role_title}", m.organization.name, "/admin/talent"
    )
    return Status(201, _request_out(_requests_qs().get(pk=r.pk)))


@router.get("/me/skill-requests", response=list[SkillRequestOut], auth=client_only)
def my_skill_requests(request):
    qs = _requests_qs().filter(organization__memberships__user=request.auth)
    return [_request_out(r) for r in qs]


# ---------- tracks ----------


class TrackProjectOut(Schema):
    project_id: UUID
    title: str
    category: str
    status: str
    order: int
    my_status: str | None  # this programmer's assignment status on it


class TrackOut(Schema):
    id: UUID
    title: str
    description: str
    technologies: list[str]
    target_level: str
    seats: int
    taken: int
    waitlist: int
    status: str
    first_look_until: datetime | None
    projects_count: int
    my_status: str | None


class TrackDetailOut(TrackOut):
    projects: list[TrackProjectOut]
    my_done: int
    blocks: list[str]
    block_messages: list[str]
    requested_by_me: bool


def _my_enrollment(track: Track, user) -> TrackEnrollment | None:
    if not user.is_programmer:
        return None
    return track.enrollments.filter(programmer__user=user).first()


def _track_out(track: Track, user) -> dict:
    mine = _my_enrollment(track, user)
    return {
        "id": track.pk,
        "title": track.title,
        "description": track.description,
        "technologies": [t.name for t in track.technologies.all()],
        "target_level": track.target_level,
        "seats": track.seats,
        "taken": services.taken_seats(track),
        "waitlist": track.enrollments.filter(status="waitlisted").count(),
        "status": track.status,
        "first_look_until": track.first_look_until,
        "projects_count": track.track_projects.count(),
        "my_status": mine.status if mine else None,
    }


def _track_detail(track: Track, user) -> dict:
    out = _track_out(track, user)
    mine = _my_enrollment(track, user)
    links = track.track_projects.select_related("project")
    assignments = {}
    if user.is_programmer:
        for a in Assignment.objects.filter(
            programmer__user=user, project_id__in=[link.project_id for link in links]
        ):
            assignments[a.project_id] = a.status
    blocks = services.enroll_blocks(my_profile(user), track) if user.is_programmer else []
    return {
        **out,
        "projects": [
            {
                "project_id": link.project_id,
                "title": link.project.title,
                "category": link.project.category,
                "status": link.project.status,
                "order": link.order,
                "my_status": assignments.get(link.project_id),
            }
            for link in links
        ],
        "my_done": services.progress_of(mine)[0] if mine else 0,
        "blocks": blocks,
        "block_messages": [services.ENROLL_BLOCKS[b] for b in blocks],
        "requested_by_me": track.skill_requests.filter(organization__memberships__user=user).exists(),
    }


VISIBLE = [TrackStatus.ENROLLING, TrackStatus.RUNNING, TrackStatus.COMPLETED]


def _visible_track(user, track_id) -> Track:
    track = get_object_or_404(Track.objects.prefetch_related("technologies"), pk=track_id)
    if track.status in VISIBLE or user.is_staff:
        return track
    if track.skill_requests.filter(organization__memberships__user=user).exists():
        return track
    raise ApiError(404, "not_found", "المسار غير موجود.")


@router.get("/tracks", response=list[TrackOut], auth=authenticated)
def list_tracks(request):
    qs = Track.objects.filter(status__in=VISIBLE).prefetch_related("technologies")
    return [_track_out(t, request.auth) for t in qs]


@router.get("/tracks/{track_id}", response=TrackDetailOut, auth=authenticated)
def get_track(request, track_id: UUID):
    return _track_detail(_visible_track(request.auth, track_id), request.auth)


@router.post("/tracks/{track_id}/enroll", response=TrackDetailOut, auth=programmer_only)
def enroll(request, track_id: UUID):
    track = _visible_track(request.auth, track_id)
    services.enroll(my_profile(request.auth), track, request=request)
    return _track_detail(track, request.auth)


@router.post("/tracks/{track_id}/drop", response=TrackDetailOut, auth=programmer_only)
def drop(request, track_id: UUID):
    track = _visible_track(request.auth, track_id)
    e = _my_enrollment(track, request.auth)
    if e is None:
        raise ApiError(409, "not_enrolled", "أنت مو مسجّل بهالمسار.")
    services.drop(e, request=request)
    return _track_detail(track, request.auth)


# ---------- admin ----------


@admin_router.get("/skill-requests", response=list[SkillRequestOut])
def admin_skill_requests(request, status: str | None = None):
    qs = _requests_qs()
    if status:
        qs = qs.filter(status=status)
    return [_request_out(r) for r in qs[:200]]


class DecideIn(Schema):
    approve: bool
    note: str = Field(default="", max_length=1000)


@admin_router.post("/skill-requests/{req_id}/decide", response=SkillRequestOut)
def admin_decide(request, req_id: UUID, payload: DecideIn):
    r = get_object_or_404(_requests_qs(), pk=req_id)
    if payload.approve is False and len(payload.note.strip()) < 10:
        raise ApiError(422, "note_required", "اكتب سبب الرفض (10 أحرف على الأقل).")
    services.decide_request(r, request.auth, approve=payload.approve, note=payload.note, request=request)
    return _request_out(_requests_qs().get(pk=r.pk))


class TrackIn(Schema):
    title: str = Field(min_length=5, max_length=150)
    description: str = Field(min_length=20, max_length=5000)
    technologies: list[str] = Field(min_length=1, max_length=8)  # slugs
    target_level: Level = "beginner"
    request_ids: list[UUID] = Field(default_factory=list, max_length=20)
    seats: int | None = Field(default=None, ge=1, le=500)


class AdminTrackOut(TrackOut):
    requests: list[SkillRequestOut]
    projects: list[TrackProjectOut]


def _admin_track(track: Track, user) -> dict:
    return {
        **_track_out(track, user),
        "requests": [_request_out(r) for r in _requests_qs().filter(track=track)],
        "projects": [
            {
                "project_id": link.project_id,
                "title": link.project.title,
                "category": link.project.category,
                "status": link.project.status,
                "order": link.order,
                "my_status": None,
            }
            for link in track.track_projects.select_related("project")
        ],
    }


@admin_router.get("/tracks", response=list[AdminTrackOut])
def admin_tracks(request):
    return [_admin_track(t, request.auth) for t in Track.objects.prefetch_related("technologies")[:100]]


@admin_router.post("/tracks", response={201: AdminTrackOut})
def admin_create_track(request, payload: TrackIn):
    techs = list(Technology.objects.filter(slug__in=payload.technologies))
    if len(techs) != len(set(payload.technologies)):
        raise ApiError(422, "unknown_technology", "تقنية غير معروفة.")
    reqs = list(SkillRequest.objects.filter(pk__in=payload.request_ids).select_related("organization"))
    if len(reqs) != len(set(payload.request_ids)):
        raise ApiError(422, "unknown_request", "طلب مهارة غير موجود.")
    track = Track.objects.create(
        title=payload.title,
        description=payload.description,
        target_level=payload.target_level,
        seats=payload.seats or services.seats_for(reqs),
        created_by=request.auth,
    )
    track.technologies.set(techs)
    services.attach_requests(track, reqs, request.auth)
    audit("track.create", actor=request.auth, target=track, request=request)
    return Status(201, _admin_track(track, request.auth))


class AttachIn(Schema):
    request_ids: list[UUID] = Field(min_length=1, max_length=20)


@admin_router.post("/tracks/{track_id}/requests", response=AdminTrackOut)
def admin_attach(request, track_id: UUID, payload: AttachIn):
    track = get_object_or_404(Track, pk=track_id)
    reqs = list(SkillRequest.objects.filter(pk__in=payload.request_ids).select_related("organization"))
    services.attach_requests(track, reqs, request.auth)
    return _admin_track(track, request.auth)


class TrackProjectIn(Schema):
    project_id: UUID
    order: int = Field(default=1, ge=1, le=50)


@admin_router.post("/tracks/{track_id}/projects", response=AdminTrackOut)
def admin_add_project(request, track_id: UUID, payload: TrackProjectIn):
    track = get_object_or_404(Track, pk=track_id)
    project = get_object_or_404(Project, pk=payload.project_id)
    services.add_project(track, project, payload.order)
    return _admin_track(track, request.auth)


@admin_router.delete("/tracks/{track_id}/projects/{project_id}", response=AdminTrackOut)
def admin_remove_project(request, track_id: UUID, project_id: UUID):
    track = get_object_or_404(Track, pk=track_id)
    if track.status not in {TrackStatus.DESIGNING, TrackStatus.ENROLLING}:
        raise ApiError(409, "track_locked", "ما تكدر تغير مشاريع مسار بدأ.")
    track.track_projects.filter(project_id=project_id).delete()
    return _admin_track(track, request.auth)


class TrackStatusIn(Schema):
    to: Literal["designing", "enrolling", "running", "completed", "archived"]


@admin_router.post("/tracks/{track_id}/status", response=AdminTrackOut)
def admin_track_status(request, track_id: UUID, payload: TrackStatusIn):
    track = get_object_or_404(Track, pk=track_id)
    services.set_status(track, payload.to, request.auth, request=request)
    return _admin_track(track, request.auth)
