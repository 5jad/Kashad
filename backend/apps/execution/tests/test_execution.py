import hashlib
import hmac
import json
from datetime import timedelta

import pytest
from django.test import override_settings
from django.utils import timezone

from apps.catalog.models import Technology
from apps.execution import github
from apps.execution.models import GitHubActivity, Milestone, RepoAccess, Review, Task
from apps.organizations.models import Organization
from apps.profiles.models import ProgrammerProfile
from apps.projects.models import Assignment, Project, ProjectReviewer, ProjectSeat

pytestmark = pytest.mark.django_db

SECRET = "test-webhook-secret"
FUTURE = (timezone.localdate() + timedelta(days=10)).isoformat()
PR = "https://github.com/kashad-org/repo/pull/3"


@pytest.fixture
def setup(api_as):
    client_call, client_user = api_as(email="client@example.com", roles=("client",))
    org = Organization.objects.get(memberships__user=client_user)
    rev_call, rev = api_as(email="rev@example.com", roles=("reviewer",), full_name="المشرف")
    prog_call, prog_user = api_as(email="prog@example.com", roles=("programmer",), full_name="المبرمج")
    profile = ProgrammerProfile.objects.get(user=prog_user)
    profile.status, profile.github_username = "active", "prog-gh"
    profile.save()
    project = Project.objects.create(
        category="free",
        organization=org,
        created_by=client_user,
        title="Clinic booking",
        summary="نظام حجوزات بسيط",
        description="x" * 120,
        expected_duration_days=20,
        status="in_progress",
    )
    project.technologies.set(Technology.objects.filter(slug="django"))
    seat = ProjectSeat.objects.create(project=project, role_title="مطوّر", weight_percent=100, status="filled")
    Assignment.objects.create(project=project, seat=seat, programmer=profile)
    ProjectReviewer.objects.create(project=project, reviewer=rev)
    return {
        "project": project,
        "client": client_call,
        "rev": rev_call,
        "prog": prog_call,
        "profile": profile,
        "api_as": api_as,
    }


def make_milestone(s, **extra):
    r = s["rev"](
        "post",
        f"/projects/{s['project'].id}/milestones",
        {"title": "المرحلة الأولى", "due_date": FUTURE, **extra},
    )
    assert r.status_code == 201, r.content
    return r.json()


def make_task(s, milestone_id, title="صفحة الحجز"):
    r = s["rev"]("post", f"/projects/{s['project'].id}/tasks", {"milestone_id": milestone_id, "title": title})
    assert r.status_code == 201, r.content
    return r.json()


# ---------- access ----------


def test_workspace_roles(setup, api_as):
    pid = setup["project"].id
    assert setup["prog"]("get", f"/projects/{pid}/workspace").json()["my_role"] == "programmer"
    assert setup["rev"]("get", f"/projects/{pid}/workspace").json()["my_role"] == "reviewer"
    client_view = setup["client"]("get", f"/projects/{pid}/workspace").json()
    assert client_view["my_role"] == "client" and client_view["github_repo"] == ""
    stranger, _ = api_as(email="x@example.com", roles=("programmer",))
    assert stranger("get", f"/projects/{pid}/workspace").status_code == 404
    other_rev, _ = api_as(email="rev2@example.com", roles=("reviewer",))
    assert other_rev("get", f"/projects/{pid}/workspace").status_code == 404


def test_only_supervisor_plans_work(setup):
    pid = setup["project"].id
    r = setup["prog"]("post", f"/projects/{pid}/milestones", {"title": "مرحلتي", "due_date": FUTURE})
    assert r.status_code == 403
    past = (timezone.localdate() - timedelta(days=1)).isoformat()
    assert (
        setup["rev"]("post", f"/projects/{pid}/milestones", {"title": "قديمة", "due_date": past}).status_code
        == 422
    )
    m = make_milestone(setup)
    t1, t2 = make_task(setup, m["id"]), make_task(setup, m["id"], "لوحة السكرتيرة")
    assert (t1["number"], t2["number"]) == (1, 2)
    assert [a["full_name"] for a in t1["assignees"]] == ["المبرمج"]  # solo → the only programmer
    assert t1["suggested_branch"] == "task/1"
    r = setup["prog"]("post", f"/projects/{pid}/tasks", {"milestone_id": m["id"], "title": "تاسك جديد"})
    assert r.status_code == 403


def test_milestone_amounts_only_for_paid_and_within_price(setup):
    project = setup["project"]
    r = setup["rev"](
        "post", f"/projects/{project.id}/milestones", {"title": "م", "due_date": FUTURE, "amount": 10}
    )
    assert r.status_code == 422  # free project, and title too short
    Project.objects.filter(pk=project.pk).update(category="paid", price_amount=1000, currency="IQD")
    assert make_milestone(setup, amount=600)["amount"] == 600
    r = setup["rev"](
        "post", f"/projects/{project.id}/milestones", {"title": "الثانية", "due_date": FUTURE, "amount": 500}
    )
    assert r.json()["code"] == "amount_exceeds_price"


def test_task_field_permissions(setup):
    m = make_milestone(setup)
    t = make_task(setup, m["id"])
    r = setup["prog"]("patch", f"/tasks/{t['id']}", {"github_branch": "task/1-booking"})
    assert r.status_code == 200 and r.json()["github_branch"] == "task/1-booking"
    assert setup["prog"]("patch", f"/tasks/{t['id']}", {"title": "عنوان آخر"}).status_code == 403
    assert setup["rev"]("patch", f"/tasks/{t['id']}", {"priority": "high"}).json()["priority"] == "high"


# ---------- full cycle ----------


def test_full_solo_cycle(setup):
    project = setup["project"]
    prog, rev, client = setup["prog"], setup["rev"], setup["client"]
    m = make_milestone(setup)
    t = make_task(setup, m["id"])

    assert prog("post", f"/tasks/{t['id']}/submit", {"pr_url": PR}).status_code == 409  # not started
    assert prog("post", f"/tasks/{t['id']}/start").json()["status"] == "in_progress"
    assert Milestone.objects.get(pk=m["id"]).status == "in_progress"

    r = prog("post", f"/tasks/{t['id']}/submit", {"pr_url": "https://example.com/not-a-pr"})
    assert r.status_code == 422 and r.json()["code"] == "pr_required"
    r = prog("post", f"/tasks/{t['id']}/submit", {"pr_url": PR, "note": "خلصت الصفحة"})
    assert r.json()["status"] == "in_review" and r.json()["comments"][0]["body"] == "خلصت الصفحة"

    queue = rev("get", "/review/queue").json()
    assert [(i["kind"], i["number"]) for i in queue] == [("task", 1)]

    r = rev("post", f"/review/tasks/{t['id']}", {"decision": "changes_requested", "comments": "قصير"})
    assert r.json()["code"] == "comments_required"
    r = rev(
        "post",
        f"/review/tasks/{t['id']}",
        {"decision": "changes_requested", "comments": "أضف تحقق من التاريخ."},
    )
    assert r.json()["status"] == "in_progress" and r.json()["review_round"] == 1

    prog("post", f"/tasks/{t['id']}/submit", {})  # PR remembered from the first submission
    assert (
        rev("post", f"/review/tasks/{t['id']}", {"decision": "approved"}).json()["code"] == "rating_required"
    )
    r = rev("post", f"/review/tasks/{t['id']}", {"decision": "approved", "comments": "ممتاز", "rating": 5})
    assert r.json()["status"] == "done" and r.json()["review_round"] == 2
    assert Milestone.objects.get(pk=m["id"]).status == "in_review"

    ws = rev("get", f"/projects/{project.id}/workspace").json()
    assert ws["can_deliver"] is False
    assert (
        rev(
            "post", f"/review/projects/{project.id}/deliver", {"comments": "تمام كلش والله", "rating": 5}
        ).status_code
        == 409
    )

    ws = rev("post", f"/review/milestones/{m['id']}", {"decision": "approved"}).json()
    assert ws["milestones"][0]["status"] == "approved" and ws["can_deliver"] is True
    assert (
        prog(
            "post", f"/review/projects/{project.id}/deliver", {"comments": "x" * 10, "rating": 5}
        ).status_code
        == 403
    )
    ws = rev(
        "post", f"/review/projects/{project.id}/deliver", {"comments": "شغل نظيف ومرتب.", "rating": 4}
    ).json()
    assert ws["status"] == "delivered" and ws["delivered_at"]
    assert Review.objects.filter(project=project, target_kind="project", rating=4).exists()

    # The client follows along but doesn't see ratings or post comments.
    detail = client("get", f"/tasks/{t['id']}").json()
    assert detail["reviews"][0]["rating"] is None
    assert client("post", f"/tasks/{t['id']}/comments", {"body": "مرحبا"}).status_code == 403
    assert client("get", f"/projects/{project.id}/activity").status_code == 403


def test_milestone_changes_and_new_task_reopens_it(setup):
    m = make_milestone(setup)
    t = make_task(setup, m["id"])
    setup["prog"]("post", f"/tasks/{t['id']}/start")
    setup["prog"]("post", f"/tasks/{t['id']}/submit", {"pr_url": PR})
    setup["rev"]("post", f"/review/tasks/{t['id']}", {"decision": "approved", "rating": 4})
    assert Milestone.objects.get(pk=m["id"]).status == "in_review"
    make_task(setup, m["id"], "تعديل إضافي")
    assert Milestone.objects.get(pk=m["id"]).status == "in_progress"


def test_comments_from_team(setup):
    m = make_milestone(setup)
    t = make_task(setup, m["id"])
    assert setup["prog"]("post", f"/tasks/{t['id']}/comments", {"body": "سؤال عن التصميم"}).status_code == 201
    assert setup["rev"]("post", f"/tasks/{t['id']}/comments", {"body": "جواب"}).status_code == 201
    assert len(setup["prog"]("get", f"/tasks/{t['id']}").json()["comments"]) == 2


def test_not_in_progress_project_is_read_only(setup):
    Project.objects.filter(pk=setup["project"].pk).update(status="delivered")
    r = setup["rev"](
        "post", f"/projects/{setup['project'].id}/milestones", {"title": "متأخرة", "due_date": FUTURE}
    )
    assert r.json()["code"] == "project_not_in_progress"


# ---------- webhook ----------


def signed(client, event, payload, secret=SECRET, delivery="d-1"):
    body = json.dumps(payload).encode()
    sig = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return client.post(
        "/api/v1/github/webhook",
        data=body,
        content_type="application/json",
        headers={"X-Hub-Signature-256": sig, "X-GitHub-Event": event, "X-GitHub-Delivery": delivery},
    )


def push_payload(repo="kashad-org/clinic", branch="task/1-booking"):
    return {
        "ref": f"refs/heads/{branch}",
        "repository": {"full_name": repo},
        "commits": [
            {
                "id": "a" * 40,
                "message": "Add booking form\n\ndetails",
                "url": "https://github.com/kashad-org/clinic/commit/aaa",
                "timestamp": "2026-12-10T10:00:00+03:00",
                "author": {"username": "prog-gh"},
            }
        ],
    }


def test_webhook_refuses_unsigned_and_without_secret(setup, client):
    assert signed(client, "push", push_payload()).status_code == 401  # no secret configured
    with override_settings(GITHUB_WEBHOOK_SECRET=SECRET):
        assert signed(client, "push", push_payload(), secret="wrong").status_code == 401
        r = client.post("/api/v1/github/webhook", data=b"{}", content_type="application/json")
        assert r.status_code == 401


@override_settings(GITHUB_WEBHOOK_SECRET=SECRET)
def test_webhook_push_and_pr_feed(setup, client):
    project = setup["project"]
    project.github_repo = "kashad-org/clinic"
    project.save()
    m = make_milestone(setup)
    t = make_task(setup, m["id"])

    assert signed(client, "ping", {"zen": "hi"}).status_code == 200
    r = signed(client, "push", push_payload())
    assert r.json()["stored"] == 1
    assert signed(client, "push", push_payload()).json()["stored"] == 0  # same delivery again
    a = GitHubActivity.objects.get()
    assert (a.task_id, a.title, a.actor_github) == (
        Task.objects.get(pk=t["id"]).pk,
        "Add booking form",
        "prog-gh",
    )

    assert signed(client, "push", push_payload(repo="someone/else"), delivery="d-2").json()["stored"] == 0

    pr = {
        "action": "opened",
        "repository": {"full_name": "Kashad-Org/Clinic"},
        "pull_request": {
            "number": 7,
            "title": "Booking page",
            "html_url": "https://github.com/kashad-org/clinic/pull/7",
            "user": {"login": "prog-gh"},
            "head": {"ref": "task/1-booking", "sha": "b" * 40},
            "updated_at": "2026-12-10T11:00:00Z",
        },
    }
    assert signed(client, "pull_request", pr, delivery="d-3").json()["stored"] == 1
    assert Task.objects.get(pk=t["id"]).pr_url == "https://github.com/kashad-org/clinic/pull/7"

    feed = setup["prog"]("get", f"/projects/{project.id}/activity").json()
    assert [f["kind"] for f in feed] == ["pull_request", "push"]
    assert feed[0]["task_number"] == 1 and feed[1]["sha"] == "aaaaaaa"


# ---------- GitHub App ----------


def test_github_off_by_default_and_helpers():
    assert github.enabled() is False
    with override_settings(GITHUB_WEBHOOK_SECRET=SECRET):
        body = b'{"a":1}'
        good = "sha256=" + hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()
        assert github.verify_signature(body, good)
        assert not github.verify_signature(body, "sha256=" + "0" * 64)
        assert not github.verify_signature(body, None)


GH = {
    "GITHUB_APP_ID": "1",
    "GITHUB_APP_INSTALLATION_ID": "2",
    "GITHUB_ORG": "kashad-org",
    "GITHUB_APP_PRIVATE_KEY": "unused-in-tests",
}


@pytest.fixture
def fake_github(monkeypatch):
    calls = []
    monkeypatch.setattr(
        github, "create_repo", lambda p: calls.append(("create", p.pk)) or "kashad-org/clinic"
    )
    monkeypatch.setattr(github, "invite", lambda repo, user: calls.append(("invite", repo, user)))
    monkeypatch.setattr(github, "revoke", lambda repo, user: calls.append(("revoke", repo, user)))
    return calls


@override_settings(**GH)
def test_repo_created_and_team_invited_when_project_starts(
    setup, fake_github, django_capture_on_commit_callbacks
):
    project = setup["project"]
    Project.objects.filter(pk=project.pk).update(status="selecting")
    project.refresh_from_db()
    with django_capture_on_commit_callbacks(execute=True):
        project.transition("in_progress")
    project.refresh_from_db()
    assert project.github_repo == "kashad-org/clinic"
    assert fake_github == [("create", project.pk), ("invite", "kashad-org/clinic", "prog-gh")]
    assert RepoAccess.objects.get().granted_at is not None

    # Access stays through delivery and warranty (bug fixes), and is revoked on cancellation.
    with django_capture_on_commit_callbacks(execute=True):
        project.transition("final_review")
        project.transition("delivered")
    assert fake_github[-1][0] == "invite"
    Project.objects.filter(pk=project.pk).update(status="awaiting_deposit")
    project.refresh_from_db()
    with django_capture_on_commit_callbacks(execute=True):
        project.transition("cancelled")
    assert fake_github[-1] == ("revoke", "kashad-org/clinic", "prog-gh")
    assert RepoAccess.objects.get().revoked_at is not None


@override_settings(**GH)
def test_programmer_without_github_username_is_recorded(setup, fake_github):
    from apps.execution.tasks import sync_access

    profile = setup["profile"]
    profile.github_username = ""
    profile.save()
    Project.objects.filter(pk=setup["project"].pk).update(github_repo="kashad-org/clinic")
    sync_access(str(setup["project"].pk))
    assert fake_github == []
    assert RepoAccess.objects.get().last_error == "no_github_username"


def test_admin_links_repo_by_hand(setup, api_as):
    admin, _ = api_as(email="admin@example.com", roles=(), is_staff=True)
    pid = setup["project"].id
    assert setup["rev"]("put", f"/review/projects/{pid}/repo", {"github_repo": "org/x"}).status_code == 403
    r = admin("put", f"/review/projects/{pid}/repo", {"github_repo": "kashad-org/clinic"})
    assert r.json()["github_repo"] == "kashad-org/clinic"
    assert admin("put", f"/review/projects/{pid}/repo", {"github_repo": "bad name"}).status_code == 422
