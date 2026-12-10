import pytest
from django.core.cache import cache
from django.test import Client

from apps.accounts.models import User

PASSWORD = "Kashad-strong-pass-2026"


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def client() -> Client:
    return Client()


@pytest.fixture
def make_user(db):
    def _make(email="user@example.com", *, roles=("programmer",), password=PASSWORD, **extra) -> User:
        # Calling again with the same email returns the same user (handy to "log in again" in tests).
        if existing := User.objects.filter(email=email).first():
            return existing
        extra.setdefault("full_name", "Test User")
        user = User.objects.create_user(email=email, password=password, **extra)
        for role in roles:
            user.grant_role(role)
        user.save()
        return user

    return _make


@pytest.fixture
def logged_in(client, make_user):
    def _login(**kwargs) -> tuple[Client, User]:
        user = make_user(**kwargs)
        client.force_login(user)
        return client, user

    return _login


@pytest.fixture
def json_client():
    """Client with JSON helpers: c.get/post/patch/put/delete(path, data) against /api/v1."""

    class JsonClient(Client):
        def call(self, method: str, path: str, data=None):
            kwargs = {"content_type": "application/json"} if data is not None else {}
            fn = getattr(self, method)
            return fn(f"/api/v1{path}", data, **kwargs) if data is not None else fn(f"/api/v1{path}")

    return JsonClient


@pytest.fixture
def api_as(make_user, json_client):
    """api_as(roles=("programmer",), email=...) -> (call, user). call("post", "/path", {...})"""

    def _as(**kwargs):
        user = make_user(**kwargs)
        c = json_client()
        c.force_login(user)
        return c.call, user

    return _as
