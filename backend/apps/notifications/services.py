"""Notifications: one row per user, pushed live over WebSocket and emailed for important kinds."""

import logging
from collections.abc import Iterable

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db import transaction

from .models import Notification

log = logging.getLogger(__name__)

# Kinds that also go out by email right away. Everything else waits for the daily digest.
EMAIL_NOW = {
    "member_left",
    "application_accepted",
    "project_delivered",
    "certificate_issued",
    "project_at_risk",
    "project_decision",
    "dispute_opened",
    "dispute_resolved",
    "reviewer_suspended",
}


def user_group(user_id) -> str:
    return f"user-{user_id}"


def _push(group: str, message: dict) -> None:
    layer = get_channel_layer()
    if layer is None:
        return
    try:
        async_to_sync(layer.group_send)(group, message)
    except Exception:  # live push is best effort; the row is already saved
        log.warning("channel push to %s failed", group, exc_info=True)


def notify(
    users: Iterable, kind: str, title: str, body: str = "", url: str = "", **payload
) -> list[Notification]:
    seen, rows = set(), []
    for user in users:
        if user is None or user.pk in seen or not user.is_active:
            continue
        seen.add(user.pk)
        rows.append(Notification(user=user, kind=kind, title=title, body=body, url=url, payload=payload))
    if not rows:
        return []
    Notification.objects.bulk_create(rows)

    def after_commit():
        for n in rows:
            _push(
                user_group(n.user_id),
                {"type": "notify", "notification": serialize(n)},
            )
        if kind in EMAIL_NOW:
            from .tasks import email_notifications

            email_notifications.delay([str(n.pk) for n in rows])

    transaction.on_commit(after_commit)
    return rows


def serialize(n: Notification) -> dict:
    return {
        "id": str(n.pk),
        "kind": n.kind,
        "title": n.title,
        "body": n.body,
        "url": n.url,
        "read": n.read_at is not None,
        "created_at": n.created_at.isoformat(),
    }
