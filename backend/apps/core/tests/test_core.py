from unittest import mock

import pytest
from channels.testing.websocket import WebsocketCommunicator
from django.contrib.auth.models import AnonymousUser

from apps.core.consumers import PingConsumer
from apps.core.state_machine import InvalidTransition, StateMachineMixin
from apps.core.tasks import ping


class Door(StateMachineMixin):
    TRANSITIONS = {"closed": {"open", "locked"}, "open": {"closed"}, "locked": {"closed"}}

    def __init__(self, status):
        self.status, self.pk = status, "door-1"
        self.save = mock.Mock()


@pytest.mark.django_db
@mock.patch("apps.core.state_machine.ContentType")
@mock.patch("apps.core.state_machine.StatusChange")
def test_allowed_transition_saves_and_records(status_change, _ct):
    door = Door("closed")
    door.transition("open", reason="test")
    assert door.status == "open"
    door.save.assert_called_once_with(update_fields=["status", "updated_at"])
    status_change.objects.create.assert_called_once()
    kwargs = status_change.objects.create.call_args.kwargs
    assert (kwargs["from_status"], kwargs["to_status"], kwargs["reason"]) == ("closed", "open", "test")


@pytest.mark.django_db
def test_forbidden_transition_raises():
    door = Door("open")
    with pytest.raises(InvalidTransition):
        door.transition("locked")
    assert door.status == "open"
    door.save.assert_not_called()


def test_can_transition():
    assert Door("closed").can_transition("locked")
    assert not Door("open").can_transition("locked")


@pytest.mark.django_db
def test_health(client):
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "database": True, "cache": True}


def test_celery_ping_runs():
    assert ping.delay().get() == "pong"


async def test_websocket_ping():
    comm = WebsocketCommunicator(PingConsumer.as_asgi(), "/ws/ping/")
    comm.scope["user"] = AnonymousUser()
    connected, _ = await comm.connect()
    assert connected
    assert await comm.receive_json_from() == {"type": "hello", "authenticated": False}
    await comm.send_json_to({"x": 1})
    assert await comm.receive_json_from() == {"type": "pong", "echo": {"x": 1}}
    await comm.disconnect()
