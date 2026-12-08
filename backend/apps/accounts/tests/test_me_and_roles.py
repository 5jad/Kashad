import pytest

from apps.core.models import AuditLog
from conftest import PASSWORD

pytestmark = pytest.mark.django_db
API = "/api/v1"


def test_update_profile(logged_in):
    client, user = logged_in()
    resp = client.patch(
        f"{API}/me", {"full_name": "اسم جديد", "preferred_language": "en"}, content_type="application/json"
    )
    assert resp.status_code == 200
    user.refresh_from_db()
    assert (user.full_name, user.preferred_language) == ("اسم جديد", "en")


def test_add_second_role(logged_in):
    client, _ = logged_in(roles=("programmer",))
    resp = client.post(f"{API}/me/roles", {"role": "client"}, content_type="application/json")
    assert sorted(resp.json()["roles"]) == ["client", "programmer"]


def test_cannot_self_grant_reviewer(logged_in):
    client, _ = logged_in()
    resp = client.post(f"{API}/me/roles", {"role": "reviewer"}, content_type="application/json")
    assert resp.status_code == 422


def test_change_password_keeps_session(logged_in):
    client, user = logged_in()
    resp = client.post(
        f"{API}/me/password",
        {"current_password": PASSWORD, "new_password": "Another-strong-pass-77"},
        content_type="application/json",
    )
    assert resp.status_code == 204
    assert client.get(f"{API}/me").status_code == 200
    user.refresh_from_db()
    assert user.check_password("Another-strong-pass-77")


def test_change_password_wrong_current(logged_in):
    client, _ = logged_in()
    resp = client.post(
        f"{API}/me/password",
        {"current_password": "nope", "new_password": "Another-strong-pass-77"},
        content_type="application/json",
    )
    assert resp.status_code == 400


def test_admin_endpoints_forbidden_for_non_admin(logged_in):
    client, _ = logged_in(roles=("programmer",))
    resp = client.get(f"{API}/admin/users")
    assert resp.status_code == 403
    assert resp.json()["code"] == "forbidden"


def test_admin_endpoints_require_login(client, db):
    assert client.get(f"{API}/admin/users").status_code == 401


def test_admin_grants_reviewer_and_audits(logged_in, make_user):
    client, admin = logged_in(email="admin@example.com", roles=("admin",))
    target = make_user(email="prog@example.com")
    resp = client.patch(
        f"{API}/admin/users/{target.pk}", {"is_reviewer": True}, content_type="application/json"
    )
    assert resp.status_code == 200
    assert "reviewer" in resp.json()["roles"]
    log = AuditLog.objects.get(action="admin.user_updated")
    assert log.actor == admin and log.data == {"is_reviewer": True}


def test_admin_cannot_deactivate_self(logged_in):
    client, admin = logged_in(email="admin@example.com", roles=("admin",))
    resp = client.patch(
        f"{API}/admin/users/{admin.pk}", {"is_active": False}, content_type="application/json"
    )
    assert resp.status_code == 400


def test_admin_list_filters_by_role(logged_in, make_user):
    client, _ = logged_in(email="admin@example.com", roles=("admin",))
    make_user(email="c@example.com", roles=("client",))
    make_user(email="p@example.com", roles=("programmer",))
    resp = client.get(f"{API}/admin/users", {"role": "client"})
    assert [u["email"] for u in resp.json()["items"]] == ["c@example.com"]


def test_deactivated_user_session_is_rejected(logged_in):
    client, user = logged_in()
    user.is_active = False
    user.save()
    assert client.get(f"{API}/me").status_code == 401
