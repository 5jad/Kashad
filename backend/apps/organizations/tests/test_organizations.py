import pytest

from apps.organizations.models import Organization, OrganizationMember

pytestmark = pytest.mark.django_db


def test_new_client_gets_personal_organization(make_user):
    user = make_user(roles=("client",))
    m = OrganizationMember.objects.get(user=user)
    assert (m.role, m.organization.kind, m.organization.name) == ("owner", "individual", user.full_name)


def test_programmer_gets_no_organization(make_user):
    assert not OrganizationMember.objects.filter(user=make_user(roles=("programmer",))).exists()


def test_create_company_and_list(api_as):
    call, _ = api_as(roles=("client",))
    resp = call(
        "post",
        "/organizations",
        {"kind": "company", "name": "شركة الرافدين", "website": "https://example.com"},
    )
    assert resp.status_code == 201, resp.content
    assert resp.json()["verified"] is False
    kinds = sorted(o["kind"] for o in call("get", "/me/organizations").json())
    assert kinds == ["company", "individual"]


def test_programmer_cannot_create_organization(api_as):
    call, _ = api_as(roles=("programmer",))
    assert call("post", "/organizations", {"kind": "company", "name": "X Co"}).status_code == 403


def _company(call) -> str:
    return call("post", "/organizations", {"kind": "company", "name": "Acme"}).json()["id"]


def test_non_member_gets_404(api_as):
    owner_call, _ = api_as(email="owner@example.com", roles=("client",))
    org_id = _company(owner_call)
    stranger_call, _ = api_as(email="stranger@example.com", roles=("client",))
    assert stranger_call("get", f"/organizations/{org_id}").status_code == 404


def test_members_flow(api_as, make_user, json_client):
    call, _ = api_as(email="owner@example.com", roles=("client",))
    org_id = _company(call)
    member = make_user(email="dev@example.com", roles=("programmer",))

    assert (
        call("post", f"/organizations/{org_id}/members", {"email": "nobody@example.com"}).status_code == 404
    )
    resp = call("post", f"/organizations/{org_id}/members", {"email": "DEV@example.com"})
    assert resp.status_code == 201
    member.refresh_from_db()
    assert member.is_client  # joining an organization grants the client role
    assert call("post", f"/organizations/{org_id}/members", {"email": "dev@example.com"}).status_code == 409

    # a plain member cannot edit, but can read and leave
    mc = json_client()
    mc.force_login(member)
    assert mc.call("patch", f"/organizations/{org_id}", {"name": "Hacked"}).status_code == 403
    assert mc.call("get", f"/organizations/{org_id}").status_code == 200
    assert mc.call("delete", f"/organizations/{org_id}/members/{member.pk}").status_code == 204


def test_individual_org_rejects_members(api_as, make_user):
    call, user = api_as(roles=("client",))
    personal = OrganizationMember.objects.get(user=user).organization
    make_user(email="x@example.com")
    resp = call("post", f"/organizations/{personal.pk}/members", {"email": "x@example.com"})
    assert resp.json()["code"] == "individual_org"


def test_last_owner_cannot_leave(api_as):
    call, user = api_as(roles=("client",))
    org_id = _company(call)
    assert call("delete", f"/organizations/{org_id}/members/{user.pk}").json()["code"] == "last_owner"


def test_admin_verification_and_reset_on_rename(api_as):
    call, _ = api_as(email="owner@example.com", roles=("client",))
    org_id = _company(call)
    admin_call, _ = api_as(email="admin@example.com", roles=("admin",))
    resp = admin_call("patch", f"/admin/organizations/{org_id}/verification", {"verified": True})
    assert resp.json()["verified"] is True

    assert call("patch", f"/organizations/{org_id}", {"sector": "تقنية"}).json()["verified"] is True
    assert call("patch", f"/organizations/{org_id}", {"name": "New Name"}).json()["verified"] is False
    assert Organization.objects.get(pk=org_id).verified_by is None


def test_admin_org_endpoints_forbidden_for_clients(api_as):
    call, _ = api_as(roles=("client",))
    assert call("get", "/admin/organizations").status_code == 403
