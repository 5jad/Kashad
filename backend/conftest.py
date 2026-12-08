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
        user = User.objects.create_user(email=email, password=password, full_name="Test User", **extra)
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
