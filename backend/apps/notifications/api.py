from datetime import datetime
from typing import Literal
from uuid import UUID

from django.shortcuts import get_object_or_404
from django.utils import timezone
from ninja import Router, Schema, Status
from pydantic import Field

from apps.accounts.permissions import authenticated
from apps.core import ratelimit
from apps.core.errors import ApiError
from apps.execution.services import role_in
from apps.projects.models import Project

from . import chat
from .models import ChatMessage, Notification
from .services import serialize

router = Router(tags=["notifications & chat"], auth=authenticated)


# ---------- notifications ----------


class NotificationOut(Schema):
    id: UUID
    kind: str
    title: str
    body: str
    url: str
    read: bool
    created_at: datetime


class NotificationsOut(Schema):
    unread: int
    items: list[NotificationOut]


class ReadIn(Schema):
    ids: list[UUID] = Field(default_factory=list, max_length=200)
    all: bool = False


@router.get("/notifications", response=NotificationsOut)
def list_notifications(request, unread_only: bool = False):
    qs = Notification.objects.filter(user=request.user)
    unread = qs.filter(read_at__isnull=True)
    items = (unread if unread_only else qs)[:50]
    return {"unread": unread.count(), "items": [serialize(n) for n in items]}


@router.post("/notifications/read", response={204: None})
def mark_read(request, payload: ReadIn):
    qs = Notification.objects.filter(user=request.user, read_at__isnull=True)
    if not payload.all:
        qs = qs.filter(pk__in=payload.ids)
    qs.update(read_at=timezone.now())
    return Status(204, None)


# ---------- project chat ----------


class ChatMessageOut(Schema):
    id: UUID
    room: str
    author_id: UUID
    author_name: str
    body: str
    created_at: datetime
    mine: bool


class ChatIn(Schema):
    body: str = Field(min_length=1, max_length=4000)


class RoomsOut(Schema):
    rooms: list[str]


def _room_access(request, project_id: UUID, room: str | None = None) -> tuple[Project, list[str]]:
    project = get_object_or_404(Project, pk=project_id)
    rooms = chat.rooms_for(role_in(request.user, project))
    if not rooms:
        raise ApiError(404, "not_found", "المشروع غير موجود.")
    if room is not None and room not in rooms:
        raise ApiError(403, "forbidden", "ما عندك وصول لهالمحادثة.")
    return project, rooms


@router.get("/projects/{project_id}/chat", response=RoomsOut)
def chat_rooms(request, project_id: UUID):
    return {"rooms": _room_access(request, project_id)[1]}


@router.get("/projects/{project_id}/chat/{room}", response=list[ChatMessageOut])
def chat_history(request, project_id: UUID, room: Literal["team", "client"], before: datetime | None = None):
    project, _ = _room_access(request, project_id, room)
    qs = ChatMessage.objects.filter(project=project, room=room).select_related("author")
    if before:
        qs = qs.filter(created_at__lt=before)
    latest = list(qs.order_by("-created_at")[:50])[::-1]
    return [chat.serialize(m, request.user) for m in latest]


@router.post("/projects/{project_id}/chat/{room}", response={201: ChatMessageOut})
def chat_send(request, project_id: UUID, room: Literal["team", "client"], payload: ChatIn):
    project, _ = _room_access(request, project_id, room)
    if project.status in chat.READ_ONLY_STATUSES:
        raise ApiError(409, "chat_closed", "المحادثة مقفولة لأن المشروع انتهى.")
    ratelimit.hit(f"chat:{request.user.pk}", limit=30, window_seconds=60)
    body = payload.body.strip()
    if not body:
        raise ApiError(422, "empty", "اكتب رسالة.")
    m = chat.post(project, room, request.user, body)
    return Status(201, chat.serialize(m, request.user))
