from datetime import timedelta

import pytest
from django.utils import timezone

from apps.execution.models import Milestone, Task
from apps.notifications.models import Notification
from apps.organizations.models import Organization
from apps.profiles.models import ProgrammerProfile
from apps.progress.models import PointsEntry
from apps.projects.models import Application, Assignment, Project, ProjectReviewer, ProjectSeat

pytestmark = pytest.mark.django_db


@pytest.fixture
def team(api_as):
    client_call, client_user = api_as(email="client@example.com", roles=("client",), full_name="العميل")
    org = Organization.objects.get(memberships__user=client_user)
    rev_call, rev = api_as(email="rev@example.com", roles=("reviewer",), full_name="المشرف")
    project = Project.objects.create(
        category="free",
        mode="team",
        organization=org,
        created_by=client_user,
        title="Clinic booking",
        summary="نظام",
        description="x" * 120,
        expected_duration_days=20,
        status="in_progress",
    )
    ProjectReviewer.objects.create(project=project, reviewer=rev)
    seats = {
        "lead": ProjectSeat.objects.create(
            project=project, position=0, role_title="قائد", is_lead=True, weight_percent=40, status="filled"
        ),
        "front": ProjectSeat.objects.create(
            project=project, position=1, role_title="فرونت", weight_percent=30, status="filled"
        ),
        "back": ProjectSeat.objects.create(
            project=project, position=2, role_title="باك", weight_percent=30, status="filled"
        ),
    }
    people = {}

    def programmer(key, name):
        call, user = api_as(email=f"{key}@example.com", roles=("programmer",), full_name=name)
        profile = ProgrammerProfile.objects.get(user=user)
        profile.status, profile.git_assessment_passed = "active", True
        profile.save()
        people[key] = {"call": call, "user": user, "profile": profile}
        return profile

    for key, name in (("lead", "القائد"), ("front", "فرونت"), ("back", "باك")):
        Assignment.objects.create(
            project=project,
            seat=seats[key],
            programmer=programmer(key, name),
            role="lead" if key == "lead" else "member",
        )
    # A runner-up for the back-end seat, turned away only because the seat filled.
    runner = programmer("runner", "الاحتياط")
    runner_app = Application.objects.create(
        project=project, seat=seats["back"], programmer=runner, status="rejected", decision_note="seat_filled"
    )
    milestone = Milestone.objects.create(
        project=project, order=1, title="المرحلة 1", due_date=timezone.localdate() + timedelta(days=10)
    )
    return {
        "project": project,
        "seats": seats,
        "people": people,
        "runner_app": runner_app,
        "milestone": milestone,
        "client": client_call,
        "rev": rev_call,
        "rev_user": rev,
        "api_as": api_as,
        "programmer": programmer,
    }


def task(t, number, weight=1, status="todo", who=()):
    obj = Task.objects.create(
        project=t["project"],
        milestone=t["milestone"],
        number=number,
        title=f"T{number}",
        weight=weight,
        status=status,
    )
    obj.assignees.set([t["people"][k]["profile"] for k in who])
    return obj


def call(t, who, method, path, body=None):
    return t["people"][who]["call"](method, path, body)


# ---------- the lead and the board ----------


def test_lead_plans_tasks_but_not_weights(team):
    pid = team["project"].pk
    back = team["people"]["back"]["profile"]
    body = {
        "milestone_id": str(team["milestone"].pk),
        "title": "API المواعيد",
        "assignee_ids": [str(back.pk)],
    }
    assert call(team, "front", "post", f"/projects/{pid}/tasks", body).status_code == 403
    r = call(team, "lead", "post", f"/projects/{pid}/tasks", body)
    assert r.status_code == 201 and r.json()["assignees"][0]["full_name"] == "باك"
    assert Notification.objects.filter(user=team["people"]["back"]["user"], kind="task_assigned").exists()

    ws = call(team, "lead", "get", f"/projects/{pid}/workspace").json()
    assert ws["is_lead"] and ws["can_plan"] and ws["mode"] == "team"
    assert call(team, "front", "get", f"/projects/{pid}/workspace").json()["can_plan"] is False

    tid = r.json()["id"]
    front = team["people"]["front"]["profile"]
    r = call(team, "lead", "patch", f"/tasks/{tid}", {"assignee_ids": [str(front.pk)], "priority": "high"})
    assert r.status_code == 200 and [a["full_name"] for a in r.json()["assignees"]] == ["فرونت"]
    # Weights decide each member's share of the points: the supervisor's call only.
    assert call(team, "lead", "patch", f"/tasks/{tid}", {"weight": 3}).status_code == 403
    assert call(team, "front", "patch", f"/tasks/{tid}", {"assignee_ids": []}).status_code == 403
    assert team["rev"]("patch", f"/tasks/{tid}", {"weight": 3}).json()["weight"] == 3
    outsider = team["programmer"]("x", "غريب")
    bad = {"assignee_ids": [str(outsider.pk)]}
    assert call(team, "lead", "patch", f"/tasks/{tid}", bad).status_code == 422


def test_member_claims_open_task(team):
    free = task(team, 1)
    taken = task(team, 2, who=("lead",))
    r = call(team, "front", "post", f"/tasks/{free.pk}/claim")
    assert r.status_code == 200 and r.json()["is_mine"]
    assert call(team, "back", "post", f"/tasks/{free.pk}/claim").status_code == 409
    assert call(team, "back", "post", f"/tasks/{taken.pk}/claim").status_code == 409
    assert team["client"]("post", f"/tasks/{task(team, 3).pk}/claim").status_code == 403


def test_contribution_follows_task_weights(team):
    task(team, 1, weight=3, status="done", who=("lead",))
    task(team, 2, weight=3, status="done", who=("lead", "front"))
    task(team, 3, weight=2, status="done", who=("lead",))
    task(team, 4, weight=2, status="in_progress", who=("back",))
    data = team["rev"]("get", f"/projects/{team['project'].pk}/team").json()
    by = {m["full_name"]: m for m in data["members"]}
    assert data["done_weight"] == 8
    assert by["القائد"]["share"] == 0.812 and by["القائد"]["imbalanced"]  # 6.5/8 vs a 40% seat
    assert by["فرونت"]["share"] == 0.188 and not by["فرونت"]["imbalanced"]
    assert by["باك"]["open_weight"] == 2 and by["باك"]["imbalanced"]  # 0% done vs 30%
    # The client sees the team, not the accounting.
    client_view = team["client"]("get", f"/projects/{team['project'].pk}/team").json()
    assert {m["share"] for m in client_view["members"]} == {0}


# ---------- leaving ----------


def test_withdrawal_frees_the_seat_and_costs_points_until_excused(team):
    pid = team["project"].pk
    open_task = task(team, 1, status="in_progress", who=("back",))
    done_task = task(team, 2, status="done", who=("back",))
    assert call(team, "back", "post", f"/projects/{pid}/withdraw", {"note": "قصير"}).status_code == 422
    r = call(team, "back", "post", f"/projects/{pid}/withdraw", {"note": "ظرف عائلي ما أكدر أكمل"})
    assert r.status_code == 200 and r.json()["can_withdraw"] is False

    a = Assignment.objects.get(programmer=team["people"]["back"]["profile"])
    assert (a.status, a.leave_reason) == ("withdrawn", "withdrew")
    team["seats"]["back"].refresh_from_db()
    assert team["seats"]["back"].status == "vacant"
    assert not open_task.assignees.exists() and done_task.assignees.exists()
    profile = team["people"]["back"]["profile"]
    profile.refresh_from_db()
    assert profile.total_points == -30 and profile.cooldown_until > timezone.now()
    assert Notification.objects.filter(user=team["people"]["lead"]["user"], kind="member_left").exists()
    assert Notification.objects.filter(user=team["rev_user"], kind="member_left").exists()
    assert (
        call(team, "back", "post", f"/projects/{pid}/withdraw", {"note": "مرة ثانية والله"}).status_code
        == 404  # off the team: the workspace is closed to them
    )

    url = f"/review/assignments/{a.pk}/excuse"
    assert call(team, "lead", "post", url, {"note": "العذر مقبول تماماً"}).status_code == 403
    assert team["rev"]("post", url, {"note": "العذر مقبول تماماً"}).status_code == 200
    profile.refresh_from_db()
    assert profile.total_points == 0 and profile.cooldown_until is None
    assert team["rev"]("post", url, {"note": "العذر مقبول تماماً"}).status_code == 409


def test_supervisor_removes_inactive_member(team):
    a = Assignment.objects.get(programmer=team["people"]["front"]["profile"])
    url = f"/review/assignments/{a.pk}/remove"
    body = {"reason": "inactive", "note": "ما رد أسبوعين ولا push"}
    assert call(team, "lead", "post", url, body).status_code == 403
    r = team["rev"]("post", url, body)
    assert r.status_code == 200
    assert {s["status"] for s in r.json()["seats"]} == {"filled", "vacant"}
    entry = PointsEntry.objects.get(programmer=team["people"]["front"]["profile"])
    assert (entry.kind, entry.points) == ("disappearance_penalty", -50)
    assert team["rev"]("post", url, body).status_code == 409


# ---------- backups ----------


def test_runner_up_fills_vacant_seat(team):
    pid = team["project"].pk
    seat = team["seats"]["back"]
    assert team["rev"]("get", f"/review/seats/{seat.pk}/backups").status_code == 409  # still filled
    call(team, "back", "post", f"/projects/{pid}/withdraw", {"note": "ظرف عائلي ما أكدر أكمل"})

    backups = team["rev"]("get", f"/review/seats/{seat.pk}/backups").json()
    assert [(b["full_name"], b["source"], b["blocked"]) for b in backups] == [("الاحتياط", "runner_up", [])]

    r = team["rev"]("post", f"/review/applications/{team['runner_app'].pk}/select")
    assert r.status_code == 200 and r.json()["status"] == "accepted"
    a = Assignment.objects.get(programmer=team["people"]["runner"]["profile"])
    assert a.is_backup and a.status == "active"
    seat.refresh_from_db()
    team["project"].refresh_from_db()
    assert seat.status == "filled" and team["project"].status == "in_progress"
    assert Notification.objects.filter(user=team["people"]["lead"]["user"], kind="backup_joined").exists()
    assert Notification.objects.filter(
        user=team["people"]["runner"]["user"], kind="application_accepted"
    ).exists()
    # The new member can work the board straight away.
    assert call(team, "runner", "post", f"/tasks/{task(team, 9).pk}/claim").status_code == 200


def test_reopened_seat_takes_new_applications(team):
    seat = team["seats"]["front"]
    a = Assignment.objects.get(programmer=team["people"]["front"]["profile"])
    team["rev"](
        "post", f"/review/assignments/{a.pk}/remove", {"reason": "removed", "note": "إعادة توزيع الفريق"}
    )
    assert team["client"]("get", "/projects").json() == []
    assert team["rev"]("post", f"/review/seats/{seat.pk}/reopen").json()["status"] == "open"
    assert [p["title"] for p in team["client"]("get", "/projects").json()] == ["Clinic booking"]

    newcomer = team["programmer"]("new", "جديد")
    r = team["people"]["new"]["call"]("post", f"/seats/{seat.pk}/applications", {"motivation": "أحب الفرونت"})
    assert r.status_code == 201
    # Whoever left this project can't come back through the reopened seat.
    r = call(team, "front", "post", f"/seats/{seat.pk}/applications", {"motivation": "أرجع"})
    assert r.status_code == 409 and "left_before" in r.json()["details"]["reasons"]

    (cand,) = team["rev"]("get", f"/review/seats/{seat.pk}/backups").json()
    assert cand["source"] == "new" and cand["programmer_id"] == str(newcomer.pk)
    assert team["rev"]("post", f"/review/applications/{cand['application_id']}/select").status_code == 200
    seat.refresh_from_db()
    assert seat.status == "filled"
    assert Assignment.objects.get(programmer=newcomer).is_backup
    # No penalty for a supervisor's reshuffle.
    assert not PointsEntry.objects.filter(programmer=team["people"]["front"]["profile"]).exists()
