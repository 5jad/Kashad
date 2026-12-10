from datetime import timedelta

import pytest
from django.utils import timezone

from apps.disputes.models import Dispute
from apps.execution.models import Review
from apps.notifications.models import Notification
from apps.organizations.models import Organization
from apps.profiles.models import ProgrammerProfile
from apps.progress import services as progress
from apps.progress.models import PointsEntry
from apps.projects.models import Application, Assignment, Project, ProjectReviewer, ProjectSeat
from apps.quality import metrics, services
from apps.quality.models import MetricsSnapshot, ReviewAudit, ReviewerStats

pytestmark = pytest.mark.django_db


@pytest.fixture
def world(api_as):
    client_call, client_user = api_as(email="client@example.com", roles=("client",), full_name="العميل")
    org = Organization.objects.get(memberships__user=client_user)
    rev_call, rev = api_as(email="rev@example.com", roles=("reviewer", "programmer"), full_name="المشرف")
    admin_call, admin = api_as(email="admin@example.com", roles=(), full_name="الإدارة", is_staff=True)
    prog_call, prog_user = api_as(email="prog@example.com", roles=("programmer",), full_name="المبرمج")
    profile = ProgrammerProfile.objects.get(user=prog_user)
    profile.status = "active"
    profile.save()

    def project(status="in_progress", title="Clinic booking", **extra):
        p = Project.objects.create(
            category="free",
            organization=org,
            created_by=client_user,
            title=title,
            summary="نظام",
            description="x" * 120,
            expected_duration_days=10,
            status=status,
            **extra,
        )
        seat = ProjectSeat.objects.create(project=p, role_title="مطوّر", weight_percent=100, status="filled")
        Assignment.objects.create(project=p, seat=seat, programmer=profile)
        ProjectReviewer.objects.create(project=p, reviewer=rev)
        return p

    return {
        "project": project,
        "client": client_call,
        "client_user": client_user,
        "rev": rev_call,
        "rev_user": rev,
        "admin": admin_call,
        "admin_user": admin,
        "prog": prog_call,
        "prog_user": prog_user,
        "profile": profile,
        "api_as": api_as,
    }


def approve(world, project=None, n=1):
    project = project or world["project"]()
    return [
        Review.objects.create(
            project=project, target_kind="project", reviewer=world["rev_user"], decision="approved", rating=4
        )
        for _ in range(n)
    ]


# ---------- sampling ----------


def test_new_reviewer_fully_audited_then_sampled(world, monkeypatch):
    project = world["project"]()
    approve(world, project, n=5)
    assert ReviewAudit.objects.filter(selected_reason="new_reviewer").count() == 5
    monkeypatch.setattr(services, "_random", lambda: 0.99)
    approve(world, project)
    assert ReviewAudit.objects.count() == 5
    monkeypatch.setattr(services, "_random", lambda: 0.05)
    approve(world, project)
    assert ReviewAudit.objects.filter(selected_reason="random_sample").count() == 1
    # Changes requested are never sampled.
    Review.objects.create(
        project=project, target_kind="project", reviewer=world["rev_user"], decision="changes_requested"
    )
    assert ReviewAudit.objects.count() == 6
    assert ReviewerStats.objects.get(reviewer=world["rev_user"]).approvals_count == 7


def test_sample_rate_never_below_floor(world):
    stats = services.stats_for(world["rev_user"])
    stats.audit_rate_override = 0.0
    assert services.audit_rate(stats) == 0.10
    stats.audit_rate_override = None
    assert services.audit_rate(stats) == 0.20


# ---------- audit decisions ----------


def test_audit_decision_rules_points_and_notification(world):
    (review,) = approve(world)
    audit = review.audit
    url = f"/admin/audits/{audit.pk}"
    assert world["rev"]("post", url, {"agrees": True}).status_code == 403  # admins only
    assert world["admin"]("get", "/admin/audits").json()[0]["target_title"] == "التسليم النهائي"
    assert world["admin"]("post", url, {"agrees": False, "notes": "قصير"}).status_code == 422
    r = world["admin"]("post", url, {"agrees": True, "notes": ""})
    assert r.status_code == 200 and r.json()["agrees"] is True and r.json()["auditor_name"] == "الإدارة"
    assert world["admin"]("post", url, {"agrees": True}).status_code == 409
    # The reviewer is also a programmer: the audited approval earns review points.
    entry = PointsEntry.objects.get(programmer__user=world["rev_user"])
    assert (entry.kind, entry.points) == ("review", 15)
    assert Notification.objects.filter(user=world["rev_user"], kind="audit_result").exists()
    assert world["admin"]("get", "/admin/audits").json() == []
    assert len(world["admin"]("get", "/admin/audits?done=true").json()) == 1


def test_admin_cannot_audit_own_review(world):
    review = Review.objects.create(
        project=world["project"](), target_kind="project", reviewer=world["admin_user"], decision="approved"
    )
    r = world["admin"]("post", f"/admin/audits/{review.audit.pk}", {"agrees": True})
    assert r.status_code == 403


def test_low_quality_puts_reviewer_under_watch_and_recovers(world, monkeypatch):
    for review in approve(world, n=5):
        services.decide(review.audit, world["admin_user"], agrees=False, notes="الاعتماد ما جان بمحله")
    stats = ReviewerStats.objects.get(reviewer=world["rev_user"])
    assert stats.quality_score == 20.0 and stats.suspended_at and stats.audit_rate_override == 1.0
    assert Notification.objects.filter(kind="reviewer_suspended", user=world["admin_user"]).exists()
    assert PointsEntry.objects.filter(kind="review_penalty").count() == 5

    # Every approval is audited while under watch, and no new project is assigned.
    monkeypatch.setattr(services, "_random", lambda: 0.99)
    (review,) = approve(world)
    assert review.audit.selected_reason == "under_watch"
    pending = world["project"](status="pending_review", title="مشروع جديد")
    ProjectReviewer.objects.filter(project=pending).delete()
    ProjectSeat.objects.filter(project=pending).update(status="open")
    r = world["admin"](
        "post",
        f"/admin/projects/{pending.pk}/decision",
        {"decision": "approved", "note": "تمام", "reviewer_id": str(world["rev_user"].pk)},
    )
    assert r.json()["code"] == "reviewer_suspended"

    # Enough good audits bring the score back above 75.
    for good in [review, *approve(world, n=10)]:
        services.decide(good.audit, world["admin_user"], agrees=True, notes="")
    stats.refresh_from_db()
    assert stats.quality_score >= 75 and stats.suspended_at is None and stats.audit_rate_override is None
    mine = world["rev"]("get", "/me/reviewer-stats").json()
    assert mine["under_watch"] is False and mine["audited_count"] == 16 and len(mine["recent_audits"]) == 16


# ---------- conflict of interest ----------


def test_reviewer_cannot_select_self_or_recent_teammate(world, api_as):
    rev_profile = ProgrammerProfile.objects.get(user=world["rev_user"])
    rev_profile.status = "active"
    rev_profile.save()
    project = world["project"](status="open", title="مشروع مفتوح")
    seat = ProjectSeat.objects.create(project=project, role_title="ثاني", weight_percent=50)
    own = Application.objects.create(project=project, seat=seat, programmer=rev_profile)
    assert (
        world["rev"]("post", f"/review/applications/{own.pk}/select").json()["code"] == "conflict_of_interest"
    )

    # The reviewer and another programmer were on the same team last month.
    _, mate_user = api_as(email="mate@example.com", roles=("programmer",))
    mate = ProgrammerProfile.objects.get(user=mate_user)
    mate.status = "active"
    mate.save()
    old = Project.objects.create(
        category="free",
        title="قديم",
        summary="s",
        description="x" * 120,
        expected_duration_days=5,
        status="closed",
        created_by=world["client_user"],
    )
    for p in (rev_profile, mate):
        s = ProjectSeat.objects.create(project=old, role_title="م", weight_percent=50, status="filled")
        Assignment.objects.create(
            project=old, seat=s, programmer=p, status="completed", left_at=timezone.now() - timedelta(days=30)
        )
    app = Application.objects.create(project=project, seat=seat, programmer=mate)
    own.delete()
    assert (
        world["rev"]("post", f"/review/applications/{app.pk}/select").json()["code"] == "conflict_of_interest"
    )
    # Four months ago is fine.
    Assignment.objects.filter(project=old).update(left_at=timezone.now() - timedelta(days=120))
    assert world["rev"]("post", f"/review/applications/{app.pk}/select").status_code == 200


# ---------- disputes ----------


def test_dispute_on_delivery_ruled_by_supervisor(world, api_as, django_capture_on_commit_callbacks):
    w = world
    project = w["project"](status="delivered", delivered_at=timezone.now())
    body = {"reason_kind": "rejection", "description": "الشغل ما يطابق المتطلبات المكتوبة بوصف المشروع أبداً."}
    stranger, _ = api_as(email="x@example.com", roles=("client",))
    assert stranger("post", f"/projects/{project.pk}/disputes", body).status_code == 403
    assert (
        w["client"]("post", f"/projects/{project.pk}/disputes", {**body, "description": "قصير"}).status_code
        == 422
    )

    with django_capture_on_commit_callbacks(execute=True):
        r = w["client"]("post", f"/projects/{project.pk}/disputes", body)
    assert r.status_code == 201, r.content
    d = r.json()
    assert d["arbiter_name"] == "المشرف" and d["can_decide"] is False
    assert d["allowed_outcomes"] == ["accept_delivery", "continue_work", "cancel_project"]
    project.refresh_from_db()
    assert project.status == "disputed"
    assert Notification.objects.filter(user=w["prog_user"], kind="dispute_opened").exists()
    assert w["prog"]("post", f"/projects/{project.pk}/disputes", body).json()["code"] == "not_disputable"

    url = f"/disputes/{d['id']}"
    assert stranger("get", url).status_code == 404
    assert [x["id"] for x in w["prog"]("get", "/disputes").json()] == [d["id"]]
    r = w["rev"]("post", f"{url}/messages", {"body": "راح أراجع المتطلبات ويا الطرفين."})
    assert r.json()["status"] == "under_review" and r.json()["messages"][0]["by_arbiter"] is True

    ruling = {
        "outcome": "accept_delivery",
        "against": "client",
        "decision": "الشغل يطابق المتطلبات المكتوبة، والتسليم مقبول.",
    }
    assert w["prog"]("post", f"{url}/decide", ruling).status_code == 403
    assert w["rev"]("post", f"{url}/decide", {**ruling, "outcome": "back_to_warranty"}).status_code == 422
    r = w["rev"]("post", f"{url}/decide", ruling)
    assert r.status_code == 200 and r.json()["status"] == "resolved"
    project.refresh_from_db()
    assert project.status == "warranty" and project.warranty_ends_at  # the ruling counts as acceptance
    assert w["client"]("post", f"{url}/messages", {"body": "بس"}).status_code == 409


def test_dispute_about_supervisor_goes_to_admins(world):
    w = world
    project = w["project"]()
    r = w["prog"](
        "post",
        f"/projects/{project.pk}/disputes",
        {"reason_kind": "reviewer_conflict", "description": "المشرف يطلب تعديلات خارج نطاق المشروع كل مرة."},
    )
    d = r.json()
    assert d["arbiter_name"] == "الإدارة"
    assert w["rev"]("get", f"/disputes/{d['id']}").json()["can_decide"] is False
    ruling = {
        "outcome": "continue_work",
        "against": "reviewer",
        "decision": "التعديلات المطلوبة خارج النطاق، يكمل الشغل.",
    }
    assert w["rev"]("post", f"/disputes/{d['id']}/decide", ruling).status_code == 403
    assert w["admin"]("post", f"/disputes/{d['id']}/decide", ruling).status_code == 200
    project.refresh_from_db()
    assert project.status == "in_progress"
    assert ReviewerStats.objects.get(reviewer=w["rev_user"]).disputes_lost == 1


def test_warranty_dispute_stops_the_clock(world):
    w = world
    ends = timezone.now() + timedelta(days=2)
    project = w["project"](status="warranty", warranty_ends_at=ends, delivered_at=timezone.now())
    d = w["client"](
        "post",
        f"/projects/{project.pk}/disputes",
        {"reason_kind": "quality", "description": "ظهر خلل بالحجز من يومين وما انصلح لحد هسه."},
    ).json()
    Dispute.objects.filter(pk=d["id"]).update(created_at=timezone.now() - timedelta(days=3))
    ruling = {
        "outcome": "back_to_warranty",
        "against": "programmers",
        "decision": "الخلل حقيقي، الفريق يصلحه بالضمان.",
    }
    assert w["rev"]("post", f"/disputes/{d['id']}/decide", ruling).status_code == 200
    project.refresh_from_db()
    assert project.status == "warranty"
    assert project.warranty_ends_at - ends >= timedelta(days=3) - timedelta(seconds=5)
    stats = progress.level_stats(w["profile"])
    assert stats["disputes_lost"] == 1
    req = progress.requirements_for("trusted", stats)
    assert next(r for r in req if r["key"] == "disputes_lost")["met"] is False


def test_work_freezes_during_dispute(world):
    w = world
    project = w["project"]()
    w["client"](
        "post",
        f"/projects/{project.pk}/disputes",
        {"reason_kind": "delay", "description": "المشروع متأخر كلش وماكو تواصل من الفريق أبداً."},
    )
    r = w["rev"]("post", f"/projects/{project.pk}/milestones", {"title": "مرحلة", "due_date": "2030-01-01"})
    assert r.json()["code"] == "project_not_in_progress"


# ---------- metrics ----------


def test_metrics_from_records(world):
    w = world
    done = w["project"](status="closed", delivered_at=timezone.now())
    w["project"](status="in_progress", title="ثاني")
    Review.objects.create(project=done, target_kind="project", reviewer=w["rev_user"], decision="approved")
    progress.Rating.objects.create(
        project=done,
        rater=w["client_user"],
        ratee=w["prog_user"],
        direction="client_to_programmer",
        quality=5,
        timeliness=4,
    )
    assert w["rev"]("get", "/admin/metrics").status_code == 403
    m = w["admin"]("get", "/admin/metrics").json()["now"]
    assert m["projects"]["total"] == 2 and m["projects"]["delivered"] == 1
    assert m["projects"]["by_status"] == {"closed": 1, "in_progress": 1}
    assert m["clients"]["positive_rate"] == 1.0 and m["clients"]["repeat_rate"] == 0.0
    assert m["execution"]["first_pass_rate"] == 1.0 and m["execution"]["on_time_rate"] == 1.0
    assert m["reviews"]["approvals"] == 1 and m["reviews"]["pending_audits"] == 1
    assert m["hire_conversion"] is None
    metrics.snapshot()
    metrics.snapshot()
    assert MetricsSnapshot.objects.count() == 1
    assert len(w["admin"]("get", "/admin/metrics").json()["history"]) == 1
    quality = w["admin"]("get", "/admin/reviewers/quality").json()
    assert quality[0]["reviewer_name"] == "المشرف" and quality[0]["audit_rate"] == 0.2
