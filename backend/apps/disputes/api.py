from datetime import datetime
from typing import Literal
from uuid import UUID

from django.db.models import Q
from django.shortcuts import get_object_or_404
from ninja import Router, Schema, Status
from pydantic import Field

from apps.accounts.permissions import authenticated
from apps.core import ratelimit
from apps.core.errors import ApiError
from apps.projects.models import Project

from . import services
from .models import Dispute, ReasonKind

router = Router(tags=["disputes"], auth=authenticated)


class DisputeIn(Schema):
    reason_kind: Literal["delay", "quality", "rejection", "reviewer_conflict", "payment", "other"]
    description: str = Field(min_length=30, max_length=5000)


class MessageIn(Schema):
    body: str = Field(min_length=1, max_length=4000)


class DecideIn(Schema):
    outcome: Literal["continue_work", "accept_delivery", "back_to_warranty", "cancel_project"]
    against: Literal["programmers", "client", "reviewer", "none"]
    decision: str = Field(min_length=20, max_length=5000)


class MessageOut(Schema):
    id: UUID
    author_name: str
    body: str
    created_at: datetime
    by_arbiter: bool


class DisputeOut(Schema):
    id: UUID
    project_id: UUID
    project_title: str
    reason_kind: str
    reason_label: str
    description: str
    opened_by_name: str
    arbiter_name: str  # "الإدارة" when admins judge
    status: str
    project_status_before: str
    outcome: str
    against: str
    decision: str
    decided_at: datetime | None
    created_at: datetime


class DisputeDetailOut(DisputeOut):
    messages: list[MessageOut]
    can_decide: bool
    allowed_outcomes: list[str]


def _out(d: Dispute) -> dict:
    return {
        "id": d.pk,
        "project_id": d.project_id,
        "project_title": d.project.title,
        "reason_kind": d.reason_kind,
        "reason_label": ReasonKind(d.reason_kind).label,
        "description": d.description,
        "opened_by_name": d.opened_by.full_name,
        "arbiter_name": d.arbiter.full_name if d.arbiter else "الإدارة",
        "status": d.status,
        "project_status_before": d.project_status_before,
        "outcome": d.outcome,
        "against": d.against,
        "decision": d.decision,
        "decided_at": d.decided_at,
        "created_at": d.created_at,
    }


def _detail(d: Dispute, user) -> dict:
    return {
        **_out(d),
        "messages": [
            {
                "id": m.pk,
                "author_name": m.author.full_name,
                "body": m.body,
                "created_at": m.created_at,
                "by_arbiter": m.author_id == d.arbiter_id or (d.arbiter_id is None and m.author.is_staff),
            }
            for m in d.messages.select_related("author")
        ],
        "can_decide": services.is_arbiter(user, d) and d.status != "resolved",
        "allowed_outcomes": services.allowed_outcomes(d),
    }


def _get(request, dispute_id: UUID) -> Dispute:
    d = get_object_or_404(Dispute.objects.select_related("project", "opened_by", "arbiter"), pk=dispute_id)
    if not services.can_see(request.user, d):
        raise ApiError(404, "not_found", "النزاع غير موجود.")
    return d


@router.post("/projects/{project_id}/disputes", response={201: DisputeDetailOut})
def open_dispute(request, project_id: UUID, payload: DisputeIn):
    ratelimit.hit(f"dispute:{request.user.pk}", limit=5, window_seconds=86400)
    project = get_object_or_404(Project, pk=project_id)
    d = services.open_dispute(project, request.user, **payload.dict(), request=request)
    return Status(201, _detail(_get(request, d.pk), request.user))


@router.get("/disputes", response=list[DisputeOut])
def my_disputes(request, project: UUID | None = None):
    user = request.user
    qs = Dispute.objects.select_related("project", "opened_by", "arbiter")
    if not user.is_staff:
        qs = qs.filter(
            Q(opened_by=user)
            | Q(arbiter=user)
            | Q(project__assignments__programmer__user=user)
            | Q(project__organization__memberships__user=user)
            | Q(project__reviewer_link__reviewer=user)
        ).distinct()
    if project:
        qs = qs.filter(project_id=project)
    return [_out(d) for d in qs[:100]]


@router.get("/disputes/{dispute_id}", response=DisputeDetailOut)
def dispute_detail(request, dispute_id: UUID):
    return _detail(_get(request, dispute_id), request.user)


@router.post("/disputes/{dispute_id}/messages", response={201: DisputeDetailOut})
def dispute_message(request, dispute_id: UUID, payload: MessageIn):
    d = _get(request, dispute_id)
    ratelimit.hit(f"dispute-msg:{request.user.pk}", limit=30, window_seconds=600)
    if not payload.body.strip():
        raise ApiError(422, "empty", "اكتب رسالة.")
    services.post_message(d, request.user, payload.body)
    return Status(201, _detail(_get(request, dispute_id), request.user))


@router.post("/disputes/{dispute_id}/decide", response=DisputeDetailOut)
def dispute_decide(request, dispute_id: UUID, payload: DecideIn):
    d = _get(request, dispute_id)
    services.decide(d, request.user, **payload.dict(), request=request)
    return _detail(_get(request, dispute_id), request.user)
