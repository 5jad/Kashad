from django.conf import settings
from django.db import models

from apps.core.models import BaseModel


class Notification(BaseModel):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    kind = models.CharField(max_length=40)
    title = models.CharField(max_length=200)
    body = models.TextField(max_length=1000, blank=True)
    url = models.CharField(max_length=300, blank=True)  # frontend path, e.g. /work/<id>
    payload = models.JSONField(default=dict, blank=True)
    read_at = models.DateTimeField(null=True, blank=True)
    emailed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "read_at"])]


class ChatRoomKind(models.TextChoices):
    TEAM = "team", "الفريق والمشرف"
    CLIENT = "client", "ويا العميل"


class ChatMessage(BaseModel):
    """A project chat message. A room is (project, kind): no separate room table is needed."""

    project = models.ForeignKey("projects.Project", on_delete=models.CASCADE, related_name="chat_messages")
    room = models.CharField(max_length=10, choices=ChatRoomKind)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    body = models.TextField(max_length=4000)
    edited_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at"]
        indexes = [models.Index(fields=["project", "room", "created_at"])]
