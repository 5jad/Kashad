"""Project chat. Messages are sent over REST (CSRF, rate limit, tests) and fanned out over WebSocket."""

from django.db import transaction

from .models import ChatMessage, ChatRoomKind
from .services import _push

# The client never sees the team room; the team, the supervisor and admins see both.
ROOMS_BY_ROLE = {
    "programmer": [ChatRoomKind.TEAM, ChatRoomKind.CLIENT],
    "reviewer": [ChatRoomKind.TEAM, ChatRoomKind.CLIENT],
    "admin": [ChatRoomKind.TEAM, ChatRoomKind.CLIENT],
    "client": [ChatRoomKind.CLIENT],
}
READ_ONLY_STATUSES = {"closed", "cancelled", "rejected"}


def rooms_for(role: str | None) -> list[str]:
    return [str(r) for r in ROOMS_BY_ROLE.get(role or "", [])]


def room_group(project_id, room: str) -> str:
    return f"chat-{project_id}-{room}"


def serialize(m: ChatMessage, viewer=None) -> dict:
    return {
        "id": str(m.pk),
        "room": m.room,
        "author_id": str(m.author_id),
        "author_name": m.author.full_name,
        "body": m.body,
        "created_at": m.created_at.isoformat(),
        "mine": viewer is not None and m.author_id == viewer.pk,
    }


def post(project, room: str, author, body: str) -> ChatMessage:
    m = ChatMessage.objects.create(project=project, room=room, author=author, body=body)
    data = serialize(m)  # "mine" is worked out by each browser from author_id
    transaction.on_commit(
        lambda: _push(room_group(project.pk, room), {"type": "chat.message", "message": data})
    )
    return m
