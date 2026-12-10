from datetime import timedelta

import pytest
from django.test import override_settings
from django.utils import timezone

from apps.catalog.models import Technology
from apps.execution import github
from apps.execution.models import Milestone, RepoAccess, Review, Task
from apps.organizations.models import Organization
from apps.profiles.models import ProgrammerProfile
from apps.progress import services
from apps.progress.models import Certificate, LevelChange, PointsEntry, Rating
from apps.projects.models import Assignment, Project, ProjectReviewer, ProjectSeat

pytestmark = pytest.mark.django_db


@pytest.fixture
def setup(api_as):
    client_call, client_user = api_as(email="client@example.com", roles=("client",))
    org = Organization.objects.get(memberships__user=client_user)
    org.sector = "الصحة"
    org.save()
    _, rev = api_as(email="rev@example.com", roles=("reviewer",), full_name="المشرف")
    prog_call, prog_user = api_as(email="prog@example.com", roles=("programmer",), full_name="المبرمج")
    profile = ProgrammerProfile.objects.get(user=prog_user)
    profile.status, profile.github_username = "active", "prog-gh"
    profile.is_public, profile.public_slug = True, "prog"
    profile.save()
    project = Project.objects.create(
        category="paid",
        price_amount=500_000,
        currency="IQD",
        difficulty="intermediate",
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
    assignment = Assignment.objects.create(project=project, seat=seat, programmer=profile)
    ProjectReviewer.objects.create(project=project, reviewer=rev)
    return {
        "project": project,
        "client": client_call,
        "client_user": client_user,
        "rev": rev,
        "prog": prog_call,
        "prog_user": prog_user,
        "profile": profile,
        "assignment": assignment,
    }


def deliver(s, rating=4, late_days=0):
    project = s["project"]
    Review.objects.create(
        project=project, target_kind="project", reviewer=s["rev"], decision="approved", rating=rating
    )
    delivered = timezone.now() + timedelta(days=project.expected_duration_days + late_days)
    Project.objects.filter(pk=project.pk).update(status="final_review", delivered_at=delivered)
    project.refresh_from_db()
    project.transition("delivered")
    return project


# ---------- points ----------


def test_report_example_211_points(setup):
    """Paid intermediate, on time, reviewer 4, client 5, first pass: 200 × 1.0 × 0.88 × 1.2 = 211."""
    project = deliver(setup, rating=4)
    services.accept(project, setup["client_user"], quality=5, timeliness=5, comment="ممتاز")
    b = services.project_points(project, setup["assignment"])
    assert (b["base"], b["time"], b["quality"], b["first_pass_bonus"], b["points"]) == (
        200,
        1.0,
        0.88,
        1.2,
        211,
    )


@pytest.mark.parametrize(("late", "factor"), [(2, 0.8), (5, 0.5)])
def test_late_delivery_reduces_points(setup, late, factor):
    project = deliver(setup, late_days=late)
    b = services.project_points(project, setup["assignment"])
    assert b["time"] == factor and b["days_late"] == late


def test_changes_requested_on_milestone_loses_first_pass_bonus(setup):
    project = deliver(setup)
    m = Milestone.objects.create(project=project, order=1, title="م1", due_date=timezone.localdate())
    Review.objects.create(
        project=project,
        target_kind="milestone",
        milestone=m,
        reviewer=setup["rev"],
        decision="changes_requested",
    )
    assert services.project_points(project, setup["assignment"])["first_pass"] is False


def test_team_share_by_task_weight(setup, api_as):
    s = setup
    project = s["project"]
    Project.objects.filter(pk=project.pk).update(mode="team", category="free", price_amount=None, currency="")
    project.refresh_from_db()
    _, other_user = api_as(email="p2@example.com", roles=("programmer",))
    other = ProgrammerProfile.objects.get(user=other_user)
    seat2 = ProjectSeat.objects.create(
        project=project, role_title="واجهات", weight_percent=50, status="filled"
    )
    a2 = Assignment.objects.create(project=project, seat=seat2, programmer=other)
    m = Milestone.objects.create(project=project, order=1, title="م1", due_date=timezone.localdate())
    t1 = Task.objects.create(project=project, milestone=m, number=1, title="a", weight=3, status="done")
    t2 = Task.objects.create(project=project, milestone=m, number=2, title="b", weight=1, status="done")
    t1.assignees.set([s["profile"]])
    t2.assignees.set([other])
    project = deliver(s, rating=5)
    mine = services.project_points(project, s["assignment"])
    theirs = services.project_points(project, a2)
    assert (mine["share"], theirs["share"]) == (0.75, 0.25)
    assert mine["team_bonus"] == 1.10
    assert mine["points"] == round(200 * 1.0 * 1.0 * 0.75 * 1.10 * 1.2)


# ---------- acceptance, warranty, closing ----------


def test_client_accepts_then_warranty_then_close_issues_certificate(setup, api_as):
    s = setup
    project = deliver(s)
    pid = project.id
    closing = s["prog"]("get", f"/projects/{pid}/closing").json()
    assert closing["status"] == "delivered" and closing["can_accept"] is False and closing["can_rate_client"]
    assert s["prog"]("post", f"/projects/{pid}/accept", {"quality": 5, "timeliness": 5}).status_code == 403
    stranger, _ = api_as(email="x@example.com", roles=("client",))
    assert stranger("post", f"/projects/{pid}/accept", {"quality": 5, "timeliness": 5}).status_code == 404

    view = s["client"]("get", f"/projects/{pid}/closing").json()
    assert view["can_accept"] and view["accept_deadline"]
    assert s["client"]("post", f"/projects/{pid}/accept", {"quality": 6, "timeliness": 5}).status_code == 422
    r = s["client"]("post", f"/projects/{pid}/accept", {"quality": 5, "timeliness": 4, "comment": "شغل نظيف"})
    assert r.status_code == 200, r.content
    assert r.json()["status"] == "warranty" and r.json()["warranty_ends_at"]
    assert Rating.objects.get().ratee == s["prog_user"]
    assert s["client"]("post", f"/projects/{pid}/accept", {"quality": 5, "timeliness": 5}).status_code == 409

    # Programmer rates the client once.
    assert (
        s["prog"]("post", f"/projects/{pid}/rate-client", {"quality": 4, "timeliness": 5}).status_code == 200
    )
    assert (
        s["prog"]("post", f"/projects/{pid}/rate-client", {"quality": 4, "timeliness": 5}).status_code == 409
    )

    # Nothing closes before the warranty ends.
    assert services.close_due() == 0
    Project.objects.filter(pk=pid).update(warranty_ends_at=timezone.now() - timedelta(minutes=1))
    assert services.close_due() == 1

    project.refresh_from_db()
    assert project.status == "closed" and project.closed_at
    cert = Certificate.objects.get()
    assert cert.programmer_name == "المبرمج" and cert.reviewer_rating == 4 and cert.reviewer_name == "المشرف"
    assert cert.verification_code.startswith("KSH-") and cert.technologies == ["Django"]
    s["profile"].refresh_from_db()
    assert s["profile"].total_points == cert.points == PointsEntry.objects.get().points > 0
    assert Assignment.objects.get(pk=s["assignment"].pk).status == "completed"

    progress = s["prog"]("get", "/me/progress").json()
    assert progress["total_points"] == cert.points and progress["next_level"] == "experienced"
    assert progress["entries"][0]["breakdown"]["points"] == cert.points
    assert progress["certificates"][0]["verification_code"] == cert.verification_code
    assert s["prog"]("get", f"/projects/{pid}/closing").json()["my_certificate"]["points"] == cert.points
    assert s["client"]("get", "/me/progress").status_code == 403


def test_client_silence_auto_accepts(setup):
    project = deliver(setup)
    assert services.auto_accept_overdue() == 0
    Project.objects.filter(pk=project.pk).update(delivered_at=timezone.now() - timedelta(days=8))
    assert services.auto_accept_overdue() == 1
    project.refresh_from_db()
    assert project.status == "warranty" and not Rating.objects.exists()


def test_training_project_closes_on_delivery(setup, django_capture_on_commit_callbacks):
    s = setup
    Project.objects.filter(pk=s["project"].pk).update(
        origin="platform", organization=None, category="training", price_amount=None, currency=""
    )
    s["project"].refresh_from_db()
    with django_capture_on_commit_callbacks(execute=True):
        project = deliver(s, rating=5)
    project.refresh_from_db()
    assert project.status == "closed"
    assert Certificate.objects.get().category == "training"


def test_confidential_project_title_is_hidden(setup):
    Project.objects.filter(pk=setup["project"].pk).update(confidential=True)
    setup["project"].refresh_from_db()
    assert services.public_title(setup["project"]) == "مشروع سري لعميل بقطاع الصحة"


# ---------- levels ----------


def test_level_promotion_never_demotes(setup):
    profile = setup["profile"]
    PointsEntry.objects.create(programmer=profile, kind="manual", points=400)
    services.refresh_total(profile)
    assert services.check_level(profile) == []  # points alone aren't enough
    for i in range(2):
        p = Project.objects.create(
            category="free",
            title=f"مشروع {i}",
            summary="s",
            description="x" * 120,
            status="closed",
            expected_duration_days=10,
            created_by=setup["client_user"],
        )
        seat = ProjectSeat.objects.create(project=p, role_title="م", weight_percent=100, status="filled")
        Assignment.objects.create(project=p, seat=seat, programmer=profile, status="completed")
        Certificate.objects.create(
            programmer=profile,
            project=p,
            programmer_name="x",
            public_title="t",
            role_title="r",
            category="free",
            difficulty="beginner",
            reviewer_rating=4,
            completed_on=timezone.localdate(),
        )
    assert services.check_level(profile) == ["experienced"]
    assert LevelChange.objects.get().to_level == "experienced"
    PointsEntry.objects.create(programmer=profile, kind="manual", points=-400)
    services.refresh_total(profile)
    assert services.check_level(profile) == [] and profile.level == "experienced"


# ---------- public ----------


def test_verify_and_public_profile(setup, client):
    project = deliver(setup)
    services.accept(project, setup["client_user"], quality=5, timeliness=5, comment="")
    project.refresh_from_db()
    services.close(project)
    cert = Certificate.objects.get()
    r = client.get(f"/api/v1/verify/{cert.verification_code.lower()}")
    assert r.status_code == 200 and r.json()["revoked"] is False and r.json()["profile_slug"] == "prog"
    assert client.get("/api/v1/verify/KSH-NOPE-NOPE").status_code == 404

    profile = client.get("/api/v1/programmers/prog").json()
    assert profile["total_points"] == cert.points
    assert profile["completed_projects"][0]["public_title"] == "Clinic booking"

    Certificate.objects.update(revoked_at=timezone.now(), revoked_reason="غش")
    r = client.get(f"/api/v1/verify/{cert.verification_code}").json()
    assert r["revoked"] is True and r["revoked_reason"] == "غش"
    assert client.get("/api/v1/programmers/prog").json()["completed_projects"] == []


# ---------- GitHub hand-over ----------


GH = {
    "GITHUB_APP_ID": "1",
    "GITHUB_APP_INSTALLATION_ID": "2",
    "GITHUB_ORG": "kashad-org",
    "GITHUB_APP_PRIVATE_KEY": "unused-in-tests",
}


@override_settings(**GH)
def test_closing_revokes_team_and_transfers_repo(setup, monkeypatch, django_capture_on_commit_callbacks):
    calls = []
    monkeypatch.setattr(github, "invite", lambda repo, user: calls.append(("invite", repo, user)))
    monkeypatch.setattr(github, "revoke", lambda repo, user: calls.append(("revoke", repo, user)))
    monkeypatch.setattr(
        github, "transfer", lambda repo, owner: calls.append(("transfer", repo, owner)) or f"{owner}/clinic"
    )
    org = setup["project"].organization
    org.github_account = "clinic-co"
    org.save()
    Project.objects.filter(pk=setup["project"].pk).update(github_repo="kashad-org/clinic")
    setup["project"].refresh_from_db()
    RepoAccess.objects.create(
        project=setup["project"],
        programmer=setup["profile"],
        github_username="prog-gh",
        granted_at=timezone.now(),
    )
    project = deliver(setup)
    services.accept(project, setup["client_user"], quality=5, timeliness=5, comment="")
    project.refresh_from_db()
    with django_capture_on_commit_callbacks(execute=True):
        services.close(project)
    assert ("revoke", "kashad-org/clinic", "prog-gh") in calls
    assert calls[-1] == ("transfer", "kashad-org/clinic", "clinic-co")
    project.refresh_from_db()
    assert project.github_repo == "clinic-co/clinic" and project.ownership_transferred_at
