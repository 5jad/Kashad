from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer

from .chat import room_group, rooms_for
from .services import user_group


class NotificationsConsumer(AsyncJsonWebsocketConsumer):
    """ws/notifications/: live notifications for the logged-in user. Read-only from the browser."""

    async def connect(self):
        user = self.scope.get("user")
        if not user or not user.is_authenticated:
            await self.close(code=4401)
            return
        self.group = user_group(user.pk)
        await self.channel_layer.group_add(self.group, self.channel_name)
        await self.accept()

    async def disconnect(self, code):
        if hasattr(self, "group"):
            await self.channel_layer.group_discard(self.group, self.channel_name)

    async def receive_json(self, content, **kwargs):
        pass  # nothing is accepted from the browser on this socket

    async def notify(self, event):
        await self.send_json({"type": "notification", "notification": event["notification"]})


@database_sync_to_async
def _allowed(user, project_id: str, room: str) -> bool:
    from apps.execution.services import role_in
    from apps.projects.models import Project

    project = Project.objects.filter(pk=project_id).first()
    return project is not None and room in rooms_for(role_in(user, project))


class ChatConsumer(AsyncJsonWebsocketConsumer):
    """ws/projects/<id>/chat/<room>/: membership is checked on connect; messages arrive from the server."""

    async def connect(self):
        user = self.scope.get("user")
        kw = self.scope["url_route"]["kwargs"]
        if not user or not user.is_authenticated or not await _allowed(user, kw["project_id"], kw["room"]):
            await self.close(code=4403)
            return
        self.group = room_group(kw["project_id"], kw["room"])
        await self.channel_layer.group_add(self.group, self.channel_name)
        await self.accept()

    async def disconnect(self, code):
        if hasattr(self, "group"):
            await self.channel_layer.group_discard(self.group, self.channel_name)

    async def receive_json(self, content, **kwargs):
        pass  # sending goes through POST /projects/{id}/chat/{room}

    async def chat_message(self, event):
        await self.send_json({"type": "message", "message": event["message"]})
