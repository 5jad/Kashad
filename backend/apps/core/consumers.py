from channels.generic.websocket import AsyncJsonWebsocketConsumer


class PingConsumer(AsyncJsonWebsocketConsumer):
    """Smoke test for the WebSocket path (Cloudflare Tunnel → Channels)."""

    async def connect(self):
        await self.accept()
        user = self.scope.get("user")
        await self.send_json({"type": "hello", "authenticated": bool(user and user.is_authenticated)})

    async def receive_json(self, content, **kwargs):
        await self.send_json({"type": "pong", "echo": content})
