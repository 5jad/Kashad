import pytest
from django.test import Client

from apps.accounts.models import User
from apps.core.models import AuditLog
from conftest import PASSWORD

pytestmark = pytest.mark.django_db
API = "/api/v1"


def register(client, **overrides):
    payload = {"email": "new@example.com", "password": PASSWORD, "full_name": "سجاد", "role": "programmer"}
    payload.update(overrides)
    return client.post(f"{API}/auth/register", payload, content_type="application/json")


def test_register_creates_user_with_role_and_logs_in(client):
    resp = register(client)
    assert resp.status_code == 201, resp.content
    body = resp.json()
    assert body["roles"] == ["programmer"]
    assert body["email_verified"] is False
    assert client.get(f"{API}/me").json()["email"] == "new@example.com"
    assert AuditLog.objects.filter(action="auth.register").count() == 1


def test_register_normalizes_email_and_rejects_duplicates(client):
    assert register(client, email="Mixed@Example.com").status_code == 201
    resp = register(Client(), email="mixed@example.COM")
    assert resp.status_code == 409
    assert resp.json()["code"] == "email_taken"


def test_register_rejects_weak_password(client):
    resp = register(client, password="1234567890")
    assert resp.status_code == 422
    assert resp.json()["code"] == "weak_password"


def test_register_cannot_self_assign_reviewer(client):
    resp = register(client, role="reviewer")
    assert resp.status_code == 422
    assert resp.json()["code"] == "validation_error"
    assert not User.objects.exists()


def test_register_requires_csrf_token():
    strict = Client(enforce_csrf_checks=True)
    resp = register(strict)
    assert resp.status_code == 403
    assert resp.json()["code"] == "csrf_failed"

    token = strict.get(f"{API}/auth/csrf").json()["csrf_token"]
    resp = strict.post(
        f"{API}/auth/register",
        {"email": "a@example.com", "password": PASSWORD, "full_name": "Ali", "role": "client"},
        content_type="application/json",
        headers={"X-CSRFToken": token},
    )
    assert resp.status_code == 201


def test_login_logout_cycle(client, make_user):
    make_user(email="p@example.com")
    resp = client.post(
        f"{API}/auth/login", {"email": "P@example.com", "password": PASSWORD}, content_type="application/json"
    )
    assert resp.status_code == 200
    assert client.get(f"{API}/me").status_code == 200
    assert client.post(f"{API}/auth/logout").status_code == 204
    resp = client.get(f"{API}/me")
    assert resp.status_code == 401
    assert resp.json()["code"] == "not_authenticated"


def test_login_wrong_password(client, make_user):
    make_user(email="p@example.com")
    resp = client.post(
        f"{API}/auth/login", {"email": "p@example.com", "password": "wrong"}, content_type="application/json"
    )
    assert resp.status_code == 401
    assert resp.json()["code"] == "invalid_credentials"


def test_login_is_rate_limited(client, make_user, settings):
    settings.LOGIN_RATE_LIMIT = 3
    make_user(email="p@example.com")
    bad = {"email": "p@example.com", "password": "wrong"}
    for _ in range(3):
        assert client.post(f"{API}/auth/login", bad, content_type="application/json").status_code == 401
    resp = client.post(f"{API}/auth/login", bad, content_type="application/json")
    assert resp.status_code == 429


def test_inactive_user_cannot_login(client, make_user):
    make_user(email="p@example.com", is_active=False)
    resp = client.post(
        f"{API}/auth/login", {"email": "p@example.com", "password": PASSWORD}, content_type="application/json"
    )
    assert resp.status_code == 401


def test_turnstile_enforced_when_configured(client, settings, monkeypatch):
    settings.TURNSTILE_SECRET_KEY = "secret"
    monkeypatch.setattr("apps.accounts.turnstile.httpx.post", lambda *a, **k: _Resp({"success": False}))
    resp = register(client, turnstile_token="bad")
    assert resp.status_code == 400
    assert resp.json()["code"] == "captcha_failed"

    monkeypatch.setattr("apps.accounts.turnstile.httpx.post", lambda *a, **k: _Resp({"success": True}))
    assert register(client, turnstile_token="good").status_code == 201


class _Resp:
    def __init__(self, data):
        self._data = data

    def json(self):
        return self._data
