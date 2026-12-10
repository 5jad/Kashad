import json

import pytest
from django.utils import timezone

from apps.catalog.models import Technology
from apps.hiring.models import CandidateView
from apps.organizations.models import Organization
from apps.profiles.models import ProgrammerProfile, ProgrammerSkill
from apps.projects.models import Assignment, Project, ProjectSeat
from apps.projects.services import can_apply
from apps.tracks import services
from apps.tracks.models import SkillRequest, Track

pytestmark = pytest.mark.django_db


@pytest.fixture
def world(api_as):
    client, client_user = api_as(email="hr@example.com", roles=("client",), full_name="الشركة")
    org = Organization.objects.get(memberships__user=client_user)
    org.verified_at = timezone.now()
    org.save()
    admin, admin_user = api_as(email="admin@example.com", roles=("admin",), full_name="الإدارة")
    django = Technology.objects.get(slug="django")

    def programmer(key):
        call, user = api_as(email=f"{key}@example.com", roles=("programmer",), full_name=f"مبرمج {key}")
        profile = ProgrammerProfile.objects.get(user=user)
        profile.status = "active"
        profile.save()
        return call, profile

    project = Project.objects.create(
        category="training",
        origin="platform",
        created_by=admin_user,
        title="Training API",
        summary="تدريب",
        description="x" * 120,
        expected_duration_days=10,
        status="open",
    )
    seat = ProjectSeat.objects.create(project=project, position=0, role_title="باك", weight_percent=100)
    return {
        "client": client,
        "client_user": client_user,
        "org": org,
        "admin": admin,
        "admin_user": admin_user,
        "django": django,
        "programmer": programmer,
        "project": project,
        "seat": seat,
        "api_as": api_as,
    }


def make_track(w, hires=1):
    r = w["client"](
        "post",
        "/skill-requests",
        {
            "organization_id": str(w["org"].pk),
            "technologies": ["django"],
            "role_title": "مطور Django مبتدئ",
            "expected_hires": hires,
            "timeframe_weeks": 8,
        },
    )
    assert r.status_code == 201, r.content
    req_id = r.json()["id"]
    assert w["admin"]("post", f"/admin/skill-requests/{req_id}/decide", {"approve": True}).status_code == 200
    r = w["admin"](
        "post",
        "/admin/tracks",
        {
            "title": "مسار Django للشركات",
            "description": "مشاريع تدريبية تبني أساس Django للتوظيف.",
            "technologies": ["django"],
            "request_ids": [req_id],
        },
    )
    assert r.status_code == 201, r.content
    track_id = r.json()["id"]
    assert r.json()["seats"] == hires * 3
    assert SkillRequest.objects.get(pk=req_id).status == "merged"
    # Can't open enrollment with no projects.
    assert w["admin"]("post", f"/admin/tracks/{track_id}/status", {"to": "enrolling"}).status_code == 409
    r = w["admin"]("post", f"/admin/tracks/{track_id}/projects", {"project_id": str(w["project"].pk)})
    assert r.status_code == 200
    assert w["admin"]("post", f"/admin/tracks/{track_id}/status", {"to": "enrolling"}).status_code == 200
    return Track.objects.get(pk=track_id)


def test_request_to_track_enrollment_and_waitlist(world):
    track = make_track(world, hires=1)  # 3 seats
    calls = [world["programmer"](f"p{i}") for i in range(4)]
    statuses = [c("post", f"/tracks/{track.pk}/enroll").json()["my_status"] for c, _ in calls]
    assert statuses == ["enrolled", "enrolled", "enrolled", "waitlisted"]
    # Enrolling twice or in a second track is refused.
    assert calls[0][0]("post", f"/tracks/{track.pk}/enroll").status_code == 409

    # The client sees the track it asked for; the list shows it to everyone once enrolling.
    assert world["client"]("get", f"/tracks/{track.pk}").json()["requested_by_me"] is True
    assert [t["id"] for t in calls[0][0]("get", "/tracks").json()] == [str(track.pk)]

    # Dropping frees a seat for the first in the waitlist, who is notified.
    r = calls[1][0]("post", f"/tracks/{track.pk}/drop")
    assert r.json()["my_status"] == "dropped"
    assert calls[3][0]("get", f"/tracks/{track.pk}").json()["my_status"] == "enrolled"
    assert calls[3][1].user.notifications.filter(kind="track_seat").exists()
    # A dropped programmer can't come back.
    assert calls[1][0]("post", f"/tracks/{track.pk}/enroll").json()["code"] == "dropped_before"


def test_track_projects_are_for_enrolled_only(world):
    track = make_track(world)
    _, outsider = world["programmer"]("out")
    call, insider = world["programmer"]("in")
    call("post", f"/tracks/{track.pk}/enroll")
    assert "track_only" in can_apply(outsider, world["seat"])
    assert "track_only" not in can_apply(insider, world["seat"])


def test_finishing_every_project_completes_the_track(world):
    track = make_track(world)
    call, profile = world["programmer"]("grad")
    call("post", f"/tracks/{track.pk}/enroll")
    Assignment.objects.create(
        project=world["project"], seat=world["seat"], programmer=profile, status="completed"
    )
    done = services.refresh_completion(profile)
    assert [e.track_id for e in done] == [track.pk]
    assert ProgrammerSkill.objects.filter(
        programmer=profile, source="track", technology=world["django"]
    ).exists()
    detail = call("get", f"/tracks/{track.pk}").json()
    assert detail["my_status"] == "completed" and detail["my_done"] == 1


def test_candidates_are_anonymous_and_logged(world):
    track = make_track(world)
    call, profile = world["programmer"]("cand")
    call("post", f"/tracks/{track.pk}/enroll")
    r = world["client"]("get", f"/tracks/{track.pk}/candidates?organization_id={world['org'].pk}")
    assert r.status_code == 200
    body = r.json()
    assert len(body) == 1 and body[0]["label"].startswith("مرشح #")
    raw = json.dumps(body, ensure_ascii=False)
    assert "مبرمج cand" not in raw and "cand@example.com" not in raw and profile.public_slug not in raw
    assert CandidateView.objects.filter(
        organization=world["org"], programmer=profile, context="track"
    ).exists()

    # Another company did not ask for this track.
    other, other_user = world["api_as"](email="other@example.com", roles=("client",))
    other_org = Organization.objects.get(memberships__user=other_user)
    r = other("get", f"/tracks/{track.pk}/candidates?organization_id={other_org.pk}")
    assert r.status_code == 404


def test_first_look_hides_graduates_from_other_companies(world):
    track = make_track(world)
    call, profile = world["programmer"]("first")
    profile.skills.create(technology=world["django"], source="assessment", score=0.9)
    call("post", f"/tracks/{track.pk}/enroll")
    Assignment.objects.create(
        project=world["project"], seat=world["seat"], programmer=profile, status="completed"
    )
    services.refresh_completion(profile)
    world["admin"]("post", f"/admin/tracks/{track.pk}/status", {"to": "running"})
    world["admin"]("post", f"/admin/tracks/{track.pk}/status", {"to": "completed"})
    track.refresh_from_db()
    assert track.first_look_until > timezone.now()

    other, other_user = world["api_as"](email="other@example.com", roles=("client",))
    other_org = Organization.objects.get(memberships__user=other_user)
    assert other("get", f"/candidates?organization_id={other_org.pk}").json() == []
    mine = world["client"]("get", f"/candidates?organization_id={world['org'].pk}&tech=django")
    assert len(mine.json()) == 1

    track.first_look_until = timezone.now()
    track.save()
    assert len(other("get", f"/candidates?organization_id={other_org.pk}").json()) == 1


def test_rejecting_a_request_needs_a_reason(world):
    r = world["client"](
        "post",
        "/skill-requests",
        {
            "organization_id": str(world["org"].pk),
            "technologies": ["django"],
            "role_title": "مطور",
            "expected_hires": 2,
            "timeframe_weeks": 4,
        },
    )
    req_id = r.json()["id"]
    path = f"/admin/skill-requests/{req_id}/decide"
    assert world["admin"]("post", path, {"approve": False}).status_code == 422
    r = world["admin"]("post", path, {"approve": False, "note": "ما عندنا مراجعين لهالتقنية حالياً."})
    assert r.json()["status"] == "rejected"
    mine = world["client"]("get", "/me/skill-requests").json()
    assert mine[0]["status"] == "rejected" and mine[0]["admin_note"]
