import pytest

from apps.catalog.models import Technology
from apps.core.models import AuditLog
from apps.core.money import split_price
from apps.organizations.models import Organization
from apps.profiles.models import ProgrammerProfile, ProgrammerSkill, SkillSource
from apps.projects.models import (
    Application,
    Assignment,
    AssignmentStatus,
    PricingConfig,
    Project,
    ProjectSeat,
)

pytestmark = pytest.mark.django_db

LONG = "وصف المشروع بالتفصيل: " + "نحتاج نظام بسيط لإدارة الطلبات مع لوحة تحكم وتقارير. " * 3


# ---------- fixtures ----------


@pytest.fixture
def client_api(api_as):
    call, user = api_as(email="client@example.com", roles=("client",))
    org = Organization.objects.get(memberships__user=user)
    return call, user, org


@pytest.fixture
def admin_api(api_as):
    return api_as(email="admin@example.com", roles=(), is_staff=True)


@pytest.fixture
def reviewer(api_as):
    return api_as(email="rev@example.com", roles=("reviewer",))


def make_programmer(api_as, email, *, level="beginner", git=False, active=True):
    call, user = api_as(email=email, roles=("programmer",), full_name=email.split("@")[0])
    profile = ProgrammerProfile.objects.get(user=user)
    profile.level = level
    profile.git_assessment_passed = git
    profile.status = "active" if active else "assessment_pending"
    profile.save()
    return call, profile


def project_payload(org, **overrides):
    data = {
        "organization_id": str(org.id),
        "category": "free",
        "title": "نظام إدارة طلبات",
        "summary": "نظام صغير لإدارة طلبات الزبائن لمحل محلي.",
        "description": LONG,
        "technologies": ["django", "postgresql"],
        "expected_duration_days": 21,
    }
    data.update(overrides)
    return data


def publish(client_call, admin_call, reviewer_user, org, seats=None, **overrides):
    project = client_call("post", "/projects", project_payload(org, **overrides)).json()
    assert client_call("post", f"/projects/{project['id']}/submit").status_code == 200
    seats = seats or [{"role_title": "مطوّر", "weight_percent": 100}]
    r = admin_call("put", f"/admin/projects/{project['id']}/seats", seats)
    assert r.status_code == 200, r.content
    r = admin_call(
        "post",
        f"/admin/projects/{project['id']}/decision",
        {"decision": "approved", "note": "", "reviewer_id": str(reviewer_user.id)},
    )
    assert r.status_code == 200, r.content
    return r.json()


# ---------- money ----------


def test_split_price_matches_policy_and_never_rounds_to_platform():
    s = split_price(1_000_000, [60, 40])
    assert (s["programmers"], s["reviewer"], s["platform"]) == (700_000, 100_000, 200_000)
    assert s["seats"] == [420_000, 280_000]
    odd = split_price(1_001, [34, 33, 33])
    assert odd["reviewer"] == 100 and odd["platform"] == 200
    assert odd["programmers"] == 701  # remainder stays with programmers
    assert sum(odd["seats"]) + odd["quality_pool"] == odd["programmers"]
    assert odd["total"] == odd["programmers"] + odd["reviewer"] + odd["platform"]


# ---------- client lifecycle ----------


def test_client_creates_edits_and_submits(client_api, api_as):
    call, _user, org = client_api
    r = call("post", "/projects", project_payload(org, description="قصير"))
    assert r.status_code == 201, r.content
    pid = r.json()["id"]
    assert r.json()["status"] == "draft"

    # Incomplete projects are not sent for review.
    r = call("post", f"/projects/{pid}/submit")
    assert r.status_code == 422 and "description" in r.json()["details"]["fields"]

    r = call("patch", f"/projects/{pid}", {"description": LONG})
    assert r.status_code == 200
    assert call("post", f"/projects/{pid}/submit").json()["status"] == "pending_review"
    # Locked while under review.
    assert call("patch", f"/projects/{pid}", {"title": "عنوان جديد هنا"}).status_code == 409
    assert AuditLog.objects.filter(action="project.submit").exists()

    # Drafts are invisible to the public and other clients.
    other, _ = api_as(email="other@example.com", roles=("client",))
    assert other("get", f"/projects/{pid}").status_code == 404
    assert other("patch", f"/projects/{pid}", {"title": "اختراق المشروع"}).status_code == 404


def test_client_cannot_use_foreign_org_or_create_training(client_api, api_as):
    call, _, org = client_api
    _, stranger = api_as(email="s@example.com", roles=("client",))
    foreign = Organization.objects.get(memberships__user=stranger)
    assert call("post", "/projects", project_payload(foreign)).status_code == 404
    assert call("post", "/projects", project_payload(org, category="training")).status_code == 403


def test_paid_project_needs_price(client_api):
    call, _, org = client_api
    r = call("post", "/projects", project_payload(org, category="paid"))
    assert r.status_code == 422
    r = call("post", "/projects", project_payload(org, category="paid", price_amount=500_000, currency="IQD"))
    assert r.status_code == 201
    assert r.json()["price"]["platform"] == 100_000


def test_delete_only_drafts(client_api):
    call, _, org = client_api
    pid = call("post", "/projects", project_payload(org)).json()["id"]
    call("post", f"/projects/{pid}/submit")
    assert call("delete", f"/projects/{pid}").status_code == 409
    pid2 = call("post", "/projects", project_payload(org)).json()["id"]
    assert call("delete", f"/projects/{pid2}").status_code == 204
    assert not Project.objects.filter(pk=pid2).exists()


# ---------- admin ----------


def test_admin_requests_changes_then_approves(client_api, admin_api, reviewer):
    call, _, org = client_api
    admin, _ = admin_api
    _, rev = reviewer
    pid = call("post", "/projects", project_payload(org)).json()["id"]
    call("post", f"/projects/{pid}/submit")
    assert [p["id"] for p in admin("get", "/admin/projects").json()] == [pid]

    r = admin("post", f"/admin/projects/{pid}/decision", {"decision": "changes_requested", "note": "قصير"})
    assert r.status_code == 422  # a real note is required
    r = admin(
        "post",
        f"/admin/projects/{pid}/decision",
        {"decision": "changes_requested", "note": "وضّح شكل التقارير المطلوبة."},
    )
    assert r.json()["status"] == "changes_requested"
    detail = call("get", f"/projects/{pid}").json()
    assert detail["review_notes"][0]["note"] == "وضّح شكل التقارير المطلوبة."

    call("patch", f"/projects/{pid}", {"requirements": "تقرير يومي PDF"})
    call("post", f"/projects/{pid}/submit")
    # Approval needs seats and a reviewer.
    r = admin("post", f"/admin/projects/{pid}/decision", {"decision": "approved", "reviewer_id": str(rev.id)})
    assert r.json()["code"] == "seats_required"
    admin("put", f"/admin/projects/{pid}/seats", [{"role_title": "مطوّر", "weight_percent": 100}])
    r = admin("post", f"/admin/projects/{pid}/decision", {"decision": "approved"})
    assert r.json()["code"] == "reviewer_required"
    r = admin("post", f"/admin/projects/{pid}/decision", {"decision": "approved", "reviewer_id": str(rev.id)})
    assert r.json()["status"] == "open"
    assert r.json()["published_at"]


@pytest.mark.parametrize(
    ("mode", "seats", "ok"),
    [
        ("solo", [{"role_title": "مطوّر", "weight_percent": 100}], True),
        (
            "solo",
            [{"role_title": "أ", "weight_percent": 50}, {"role_title": "ب", "weight_percent": 50}],
            False,
        ),
        (
            "team",
            [{"role_title": "فرونت", "weight_percent": 50}, {"role_title": "باك", "weight_percent": 40}],
            False,
        ),
        (
            "team",
            [
                {"role_title": "قائد", "weight_percent": 30, "is_lead": True},
                {"role_title": "قائد ثاني", "weight_percent": 30, "is_lead": True},
                {"role_title": "باك", "weight_percent": 40},
            ],
            False,
        ),
        (
            "team",
            [{"role_title": "فرونت", "weight_percent": 97}, {"role_title": "باك", "weight_percent": 3}],
            False,
        ),
        (
            "team",
            [
                {"role_title": "قائد", "weight_percent": 30, "is_lead": True},
                {"role_title": "فرونت", "weight_percent": 35},
                {"role_title": "باك", "weight_percent": 35},
            ],
            True,
        ),
    ],
)
def test_seat_rules(client_api, admin_api, mode, seats, ok):
    call, _, org = client_api
    admin, _ = admin_api
    pid = call("post", "/projects", project_payload(org, mode=mode)).json()["id"]
    call("post", f"/projects/{pid}/submit")
    r = admin("put", f"/admin/projects/{pid}/seats", seats)
    assert (r.status_code == 200) is ok, r.content


def test_paid_seat_amounts_and_price_floor(client_api, admin_api, reviewer):
    call, _, org = client_api
    admin, _ = admin_api
    _, rev = reviewer
    payload = project_payload(
        org, category="paid", price_amount=1_000_000, currency="IQD", mode="team", required_level="beginner"
    )
    pid = call("post", "/projects", payload).json()["id"]
    call("post", f"/projects/{pid}/submit")
    seats = [
        {"role_title": "قائد", "weight_percent": 40, "is_lead": True, "required_level": "experienced"},
        {"role_title": "مطوّر", "weight_percent": 60, "required_level": "beginner"},
    ]
    detail = admin("put", f"/admin/projects/{pid}/seats", seats).json()
    assert [s["amount"] for s in detail["seats"]] == [280_000, 420_000]

    decision = {"decision": "approved", "reviewer_id": str(rev.id)}
    r = admin("post", f"/admin/projects/{pid}/decision", decision)
    assert r.json()["code"] == "price_below_floor"  # no pricing configured yet
    PricingConfig.objects.create(
        currency="IQD", min_price_beginner=2_000_000, min_price_intermediate=4_000_000
    )
    assert admin("post", f"/admin/projects/{pid}/decision", decision).json()["code"] == "price_below_floor"
    PricingConfig.objects.filter(currency="IQD").update(min_price_beginner=500_000)
    r = admin("post", f"/admin/projects/{pid}/decision", decision)
    assert r.json()["status"] == "awaiting_deposit"  # money phase opens it later


def test_paid_team_needs_member_below_lead(client_api, admin_api):
    call, _, org = client_api
    admin, _ = admin_api
    payload = project_payload(org, category="paid", price_amount=1_000_000, currency="IQD", mode="team")
    pid = call("post", "/projects", payload).json()["id"]
    call("post", f"/projects/{pid}/submit")
    seats = [
        {"role_title": "قائد", "weight_percent": 50, "is_lead": True, "required_level": "experienced"},
        {"role_title": "مطوّر", "weight_percent": 50, "required_level": "experienced"},
    ]
    assert admin("put", f"/admin/projects/{pid}/seats", seats).status_code == 422


def test_admin_creates_training_project(admin_api):
    admin, _ = admin_api
    r = admin(
        "post",
        "/projects",
        {
            "category": "training",
            "title": "متجر إلكتروني تدريبي",
            "summary": "مشروع تدريبي لبناء متجر بسيط.",
            "description": LONG,
            "technologies": ["react"],
            "expected_duration_days": 14,
        },
    )
    assert r.status_code == 201, r.content
    pid = r.json()["id"]
    assert r.json()["origin"] == "platform"
    assert admin("post", f"/projects/{pid}/submit").json()["disclaimer_text"]


# ---------- browsing ----------


def test_browse_shows_open_only_and_hides_confidential_client(client_api, admin_api, reviewer, client):
    call, _, org = client_api
    admin, _ = admin_api
    _, rev = reviewer
    publish(call, admin, rev, org, title="مشروع علني للجميع", technologies=["react"])
    publish(call, admin, rev, org, title="مشروع سري للشركة", confidential=True)
    call("post", "/projects", project_payload(org, title="مسودة ما تظهر"))

    r = client.get("/api/v1/projects")
    titles = {p["title"]: p for p in r.json()}
    assert set(titles) == {"مشروع علني للجميع", "مشروع سري للشركة"}
    assert titles["مشروع سري للشركة"]["organization_name"] is None
    assert titles["مشروع علني للجميع"]["organization_name"] == org.name
    assert [p["title"] for p in client.get("/api/v1/projects?tech=react").json()] == ["مشروع علني للجميع"]

    secret = client.get(f"/api/v1/projects/{titles['مشروع سري للشركة']['id']}").json()
    assert secret["description"] == ""  # anonymous visitors don't read confidential details


# ---------- applying ----------


@pytest.fixture
def open_project(client_api, admin_api, reviewer):
    call, _, org = client_api
    admin, _ = admin_api
    _, rev = reviewer
    return publish(call, admin, rev, org)


def seat_id(project):
    return project["seats"][0]["id"]


def test_apply_and_withdraw(api_as, open_project):
    call, _profile = make_programmer(api_as, "p1@example.com")
    r = call("post", f"/seats/{seat_id(open_project)}/applications", {"motivation": "أحب أتعلم Django"})
    assert r.status_code == 201, r.content
    app_id = r.json()["id"]
    again = call("post", f"/seats/{seat_id(open_project)}/applications", {})
    assert again.status_code == 409 and "already_applied" in again.json()["details"]["reasons"]

    detail = call("get", f"/projects/{open_project['id']}").json()
    assert detail["seats"][0]["my_application"] == "submitted"
    assert call("get", "/me/applications").json()[0]["id"] == app_id

    assert call("delete", f"/applications/{app_id}").json()["status"] == "withdrawn"
    # After withdrawing the programmer may apply again.
    assert call("post", f"/seats/{seat_id(open_project)}/applications", {}).status_code == 201


def test_inactive_programmer_cannot_apply(api_as, open_project):
    call, _ = make_programmer(api_as, "new@example.com", active=False)
    r = call("post", f"/seats/{seat_id(open_project)}/applications", {})
    assert r.status_code == 409
    assert r.json()["details"]["reasons"] == ["inactive_or_waitlisted"]


def test_team_project_requires_git(api_as, client_api, admin_api, reviewer):
    call, _, org = client_api
    admin, _ = admin_api
    _, rev = reviewer
    seats = [{"role_title": "فرونت", "weight_percent": 50}, {"role_title": "باك", "weight_percent": 50}]
    project = publish(call, admin, rev, org, seats=seats, mode="team")
    prog, _ = make_programmer(api_as, "nogit@example.com")
    r = prog("post", f"/seats/{seat_id(project)}/applications", {})
    assert "git_required" in r.json()["details"]["reasons"]
    prog2, _ = make_programmer(api_as, "git@example.com", git=True)
    assert prog2("post", f"/seats/{seat_id(project)}/applications", {}).status_code == 201


def test_level_rules(api_as, client_api, admin_api, reviewer):
    call, _, org = client_api
    admin, _ = admin_api
    _, rev = reviewer
    seats = [{"role_title": "مطوّر", "weight_percent": 100, "required_level": "experienced"}]
    project = publish(call, admin, rev, org, seats=seats)
    beginner, _ = make_programmer(api_as, "b@example.com")
    r = beginner("post", f"/seats/{seat_id(project)}/applications", {})
    assert r.json()["details"]["reasons"] == ["level_too_low"]

    # Paid: exact level only, and one completed project first.
    PricingConfig.objects.create(currency="USD", min_price_beginner=10_000, min_price_intermediate=20_000)
    paid = publish(call, admin, rev, org, category="paid", price_amount=50_000, currency="USD")
    Project.objects.filter(pk=paid["id"]).update(status="open")  # deposit arrives in the money phase
    trusted, _ = make_programmer(api_as, "t@example.com", level="trusted")
    reasons = trusted("post", f"/seats/{seat_id(paid)}/applications", {}).json()["details"]["reasons"]
    assert "level_ceiling" in reasons
    fresh, _ = make_programmer(api_as, "f@example.com")
    reasons = fresh("post", f"/seats/{seat_id(paid)}/applications", {}).json()["details"]["reasons"]
    assert reasons == ["needs_one_completed_project"]


def test_confidential_requires_nda(api_as, client_api, admin_api, reviewer):
    call, _, org = client_api
    admin, _ = admin_api
    _, rev = reviewer
    project = publish(call, admin, rev, org, confidential=True)
    prog, _ = make_programmer(api_as, "nda@example.com")
    assert prog("post", f"/seats/{seat_id(project)}/applications", {}).json()["code"] == "nda_required"
    assert prog("post", f"/seats/{seat_id(project)}/applications", {"accept_nda": True}).status_code == 201
    assert Application.objects.get().nda_accepted_at is not None


# ---------- ranking & selection ----------


def test_ranking_prefers_verified_skills_and_newcomers(api_as, open_project):
    _, strong = make_programmer(api_as, "strong@example.com")
    _, weak = make_programmer(api_as, "weak@example.com")
    django = Technology.objects.get(slug="django")
    ProgrammerSkill.objects.create(
        programmer=strong, technology=django, source=SkillSource.ASSESSMENT, score=0.9
    )
    ProgrammerSkill.objects.create(programmer=weak, technology=django, source=SkillSource.SELF)

    for email in ("strong@example.com", "weak@example.com"):
        c, _ = api_as(email=email, roles=("programmer",))
        c("post", f"/seats/{seat_id(open_project)}/applications", {})
    rev_call, _ = api_as(email="rev@example.com", roles=("reviewer",))
    ranked = rev_call("get", f"/review/projects/{open_project['id']}/applications").json()
    assert next(a["programmer_name"] for a in ranked) == strong.user.full_name
    top = ranked[0]["ranking_breakdown"]
    assert top["skills"] == 0.45  # 0.9 on django, nothing on postgresql
    assert top["fairness"] == 1.0  # no completed projects yet → full fairness bonus


def test_only_assigned_reviewer_sees_applicants(api_as, open_project):
    other, _ = api_as(email="rev2@example.com", roles=("reviewer",))
    assert other("get", f"/review/projects/{open_project['id']}/applications").status_code == 404
    prog, _ = make_programmer(api_as, "x@example.com")
    assert prog("get", f"/review/projects/{open_project['id']}/applications").status_code == 403


def test_select_fills_seat_and_starts_project(api_as, open_project):
    a, pa = make_programmer(api_as, "a@example.com")
    b, _ = make_programmer(api_as, "b2@example.com")
    app_a = a("post", f"/seats/{seat_id(open_project)}/applications", {}).json()["id"]
    app_b = b("post", f"/seats/{seat_id(open_project)}/applications", {}).json()["id"]
    rev_call, _ = api_as(email="rev@example.com", roles=("reviewer",))

    r = rev_call("post", f"/review/applications/{app_a}/select")
    assert r.status_code == 200, r.content
    assert r.json()["status"] == "accepted"
    assert r.json()["project_status"] == "in_progress"
    assert Application.objects.get(pk=app_b).status == "rejected"
    assert ProjectSeat.objects.get(pk=seat_id(open_project)).status == "filled"
    assignment = Assignment.objects.get()
    assert assignment.programmer == pa and assignment.status == AssignmentStatus.ACTIVE
    assert a("get", "/me/assignments").json()[0]["project_title"] == open_project["title"]
    # Selecting again on a filled seat fails.
    assert rev_call("post", f"/review/applications/{app_b}/select").status_code == 409


def test_active_limit_blocks_second_project(api_as, client_api, admin_api, reviewer, open_project):
    call, _, org = client_api
    admin, _ = admin_api
    _, rev = reviewer
    second = publish(call, admin, rev, org, title="مشروع ثاني للتجربة")
    prog, _ = make_programmer(api_as, "busy@example.com")
    app = prog("post", f"/seats/{seat_id(open_project)}/applications", {}).json()["id"]
    app2 = prog("post", f"/seats/{seat_id(second)}/applications", {}).json()["id"]
    rev_call, _ = api_as(email="rev@example.com", roles=("reviewer",))
    rev_call("post", f"/review/applications/{app}/select")
    # A beginner holds one active project at a time.
    r = rev_call("post", f"/review/applications/{app2}/select")
    assert r.status_code == 409 and "active_limit" in r.json()["details"]["reasons"]


def test_team_project_stays_selecting_until_all_seats_filled(api_as, client_api, admin_api, reviewer):
    call, _, org = client_api
    admin, _ = admin_api
    _, rev = reviewer
    seats = [{"role_title": "فرونت", "weight_percent": 50}, {"role_title": "باك", "weight_percent": 50}]
    project = publish(call, admin, rev, org, seats=seats, mode="team")
    front, back = project["seats"][0]["id"], project["seats"][1]["id"]
    p1, _ = make_programmer(api_as, "front@example.com", git=True)
    p2, _ = make_programmer(api_as, "back@example.com", git=True)
    a1 = p1("post", f"/seats/{front}/applications", {}).json()["id"]
    a2 = p2("post", f"/seats/{back}/applications", {}).json()["id"]
    rev_call, _ = api_as(email="rev@example.com", roles=("reviewer",))
    assert rev_call("post", f"/review/applications/{a1}/select").json()["project_status"] == "selecting"
    assert rev_call("post", f"/review/applications/{a2}/select").json()["project_status"] == "in_progress"


def test_reject_application(api_as, open_project):
    prog, _ = make_programmer(api_as, "r@example.com")
    app = prog("post", f"/seats/{seat_id(open_project)}/applications", {}).json()["id"]
    rev_call, _ = api_as(email="rev@example.com", roles=("reviewer",))
    r = rev_call("post", f"/review/applications/{app}/reject", {"note": "مهارات ما تطابق"})
    assert r.json()["status"] == "rejected"
    assert rev_call("get", "/review/projects").json()[0]["id"] == open_project["id"]
