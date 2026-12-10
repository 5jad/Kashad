from django.urls import path, re_path

from apps.core.consumers import PingConsumer
from apps.notifications.consumers import ChatConsumer, NotificationsConsumer

websocket_urlpatterns = [
    path("ws/ping/", PingConsumer.as_asgi()),
    path("ws/notifications/", NotificationsConsumer.as_asgi()),
    re_path(
        r"^ws/projects/(?P<project_id>[0-9a-f-]{36})/chat/(?P<room>team|client)/$", ChatConsumer.as_asgi()
    ),
]
