import re
from datetime import timedelta

import pytest
from asgiref.sync import sync_to_async
from channels.routing import URLRouter
from channels.testing import WebsocketCommunicator
from django.core import mail
from django.test import Client
from django.utils import timezone

from apps.accounts.models import User
from apps.catalog.models import Technology
from apps.execution.models import Milestone, Task
from apps.execution.tasks import scan_deadlines
from apps.notifications import chat
from apps.notifications.models import ChatMessage, Notification
from apps.notifications.tasks import daily_digest
from apps.organizations.models import Organization
from apps.profiles.models import ProgrammerProfile
from apps.projects.models import Application, Assignment, Project, ProjectReviewer, ProjectSeat
from config.routing import websocket_urlpatterns
from conftest import PASSWORD

pytestmark = pytest.mark.django_db
API = "/api/v1"


def link_from(message, path: str) -> str:
    found = re.search(rf"http://localhost:3000{path}\?(\S+)", message.body)
    assert found, message.body
    return found.group(1)


# ---------- account emails ----------


def test_register_sends_verification_and_link_verifies(client, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        r = client.post(
            f"{API}/auth/register",
            {
                "email": "new@example.com",
                "password": PASSWORD,
                "full_name": "مبرمج جديد",
                "role": "programmer",
            },
            content_type="application/json",
        )
    assert r.status_code == 201
    assert len(mail.outbox) == 1 and mail.outbox[0].to == ["new@example.com"]
    assert 'dir="rtl"' in mail.outbox[0].alternatives[0][0]
    token = link_from(mail.outbox[0], "/verify-email").removeprefix("token=")

    bad = Client().post(f"{API}/auth/verify-email", {"token": token + "x"}, content_type="application/json")
    assert bad.status_code == 400
    ok = Client().post(f"{API}/auth/verify-email", {"token": token}, content_type="application/json")
    assert ok.status_code == 204
    assert client.get(f"{API}/me").json()["email_verified"] is True
    # Already verified: asking again sends nothing.
    client.post(f"{API}/auth/verify-email/send")
    assert len(mail.outbox) == 1


def test_verification_link_dies_when_email_changes(make_user):
    from apps.accounts.emails import make_verify_token, read_verify_token

    user = make_user(email="a@example.com")
    token = make_verify_token(user)
    User.objects.filter(pk=user.pk).update(email="b@example.com")
    assert read_verify_token(token) is None


def test_password_reset_flow(client, make_user):
    user = make_user(email="forgot@example.com")
    old_session = Client()
    old_session.force_login(user)

    r = client.post(
        f"{API}/auth/password-reset", {"email": "nobody@example.com"}, content_type="application/json"
    )
    assert r.status_code == 204 and mail.outbox == []  # same answer for unknown emails
    client.post(
        f"{API}/auth/password-reset", {"email": "FORGOT@example.com"}, content_type="application/json"
    )
    assert len(mail.outbox) == 1
    query = dict(p.split("=", 1) for p in link_from(mail.outbox[0], "/reset-password").split("&"))

    body = {**query, "new_password": "short"}
    assert (
        client.post(f"{API}/auth/password-reset/confirm", body, content_type="application/json").status_code
        == 422
    )
    body["new_password"] = "A-much-better-pass-2027"
    assert (
        client.post(f"{API}/auth/password-reset/confirm", body, content_type="application/json").status_code
        == 204
    )
    # One use only, the old session is gone, and the new password works.
    again = client.post(f"{API}/auth/password-reset/confirm", body, content_type="application/json")
    assert again.status_code == 400
    assert old_session.get(f"{API}/me").status_code == 401
    user.refresh_from_db()
    assert user.check_password("A-much-better-pass-2027") and user.email_verified_at is not None


def test_password_reset_is_rate_limited(client, make_user):
    make_user(email="spam@example.com")
    for _ in range(3):
        client.post(
            f"{API}/auth/password-reset", {"email": "spam@example.com"}, content_type="application/json"
        )
    r = client.post(
        f"{API}/auth/password-reset", {"email": "spam@example.com"}, content_type="application/json"
    )
    assert r.status_code == 429


# ---------- project fixture ----------


@pytest.fixture
def setup(api_as):
    client_call, client_user = api_as(email="client@example.com", roles=("client",), full_name="العميل")
    org = Organization.objects.get(memberships__user=client_user)
    rev_call, rev = api_as(email="rev@example.com", roles=("reviewer",), full_name="المشرف")
    prog_call, prog_user = api_as(email="prog@example.com", roles=("programmer",), full_name="المبرمج")
    profile = ProgrammerProfile.objects.get(user=prog_user)
    profile.status = "active"
    profile.save()
    project = Project.objects.create(
        category="free",
        organization=org,
        created_by=client_user,
        title="Clinic booking",
        summary="نظام حجوزات",
        description="x" * 120,
        expected_duration_days=10,
        status="in_progress",
    )
    project.technologies.set(Technology.objects.filter(slug="django"))
    seat = ProjectSeat.objects.create(project=project, role_title="مطوّر", weight_percent=100, status="filled")
    assignment = Assignment.objects.create(project=project, seat=seat, programmer=profile)
    ProjectReviewer.objects.create(project=project, reviewer=rev)
    return {
        "project": project,
        "seat": seat,
        "assignment": assignment,
        "client": client_call,
        "client_user": client_user,
        "rev": rev_call,
        "rev_user": rev,
        "prog": prog_call,
        "prog_user": prog_user,
        "profile": profile,
    }


def kinds(user) -> list[str]:
    return list(Notification.objects.filter(user=user).values_list("kind", flat=True))


# ---------- notifications ----------


def test_selection_notifies_and_emails_programmer(api_as, setup, django_capture_on_commit_callbacks):
    project = setup["project"]
    Project.objects.filter(pk=project.pk).update(status="open")
    seat2 = ProjectSeat.objects.create(project=project, role_title="واجهات", weight_percent=50)
    _, other = api_as(email="p2@example.com", roles=("programmer",))
    profile = ProgrammerProfile.objects.get(user=other)
    profile.status = "active"
    profile.save()
    app = Application.objects.create(project=project, seat=seat2, programmer=profile)
    with django_capture_on_commit_callbacks(execute=True):
        r = setup["rev"]("post", f"/review/applications/{app.pk}/select")
    assert r.status_code == 200, r.content
    assert "application_accepted" in kinds(other)
    assert [m.to for m in mail.outbox] == [["p2@example.com"]]
    assert Notification.objects.get(user=other, kind="application_accepted").emailed_at is not None


def test_task_flow_notifies_reviewer_then_programmer(setup):
    s = setup
    m = Milestone.objects.create(
        project=s["project"], order=1, title="المرحلة", due_date=timezone.localdate()
    )
    t = s["rev"](
        "post", f"/projects/{s['project'].id}/tasks", {"milestone_id": str(m.pk), "title": "صفحة الحجز"}
    )
    tid = t.json()["id"]
    assert "task_assigned" in kinds(s["prog_user"])
    s["prog"]("post", f"/tasks/{tid}/start")
    s["prog"]("post", f"/tasks/{tid}/submit", {"pr_url": "https://github.com/o/r/pull/1", "note": ""})
    assert "task_submitted" in kinds(s["rev_user"])
    s["rev"]("post", f"/review/tasks/{tid}", {"decision": "approved", "comments": "", "rating": 5})
    assert kinds(s["prog_user"]).count("task_reviewed") == 1


def test_list_and_mark_read_only_own(setup, api_as):
    s = setup
    Notification.objects.create(user=s["prog_user"], kind="x", title="واحد")
    n2 = Notification.objects.create(user=s["prog_user"], kind="x", title="اثنين")
    Notification.objects.create(user=s["client_user"], kind="x", title="مال غيري")
    body = s["prog"]("get", "/notifications").json()
    assert body["unread"] == 2 and {i["title"] for i in body["items"]} == {"واحد", "اثنين"}
    # Someone else's id is ignored.
    other = Notification.objects.get(user=s["client_user"])
    s["prog"]("post", "/notifications/read", {"ids": [str(n2.pk), str(other.pk)]})
    assert s["prog"]("get", "/notifications").json()["unread"] == 1
    assert Notification.objects.get(pk=other.pk).read_at is None
    s["prog"]("post", "/notifications/read", {"all": True})
    assert s["prog"]("get", "/notifications?unread_only=true").json() == {"unread": 0, "items": []}


def test_delivery_notifies_client(setup, django_capture_on_commit_callbacks):
    project = setup["project"]
    Project.objects.filter(pk=project.pk).update(status="final_review")
    project.refresh_from_db()
    with django_capture_on_commit_callbacks(execute=True):
        project.transition("delivered")
    assert "project_delivered" in kinds(setup["client_user"])
    assert mail.outbox[0].to == ["client@example.com"]


def test_daily_digest_groups_unread(setup):
    for i in range(3):
        Notification.objects.create(user=setup["prog_user"], kind="x", title=f"تنبيه {i}")
    Notification.objects.create(user=setup["prog_user"], kind="x", title="مقروء", read_at=timezone.now())
    assert daily_digest() == 1
    assert len(mail.outbox) == 1 and "3" in mail.outbox[0].subject
    assert "مقروء" not in mail.outbox[0].body
    assert daily_digest() == 0  # nothing twice


# ---------- deadlines ----------


def age(s, days: int) -> None:
    Assignment.objects.filter(pk=s["assignment"].pk).update(joined_at=timezone.now() - timedelta(days=days))


def test_deadline_reminder_once(setup):
    age(setup, 8)  # 10-day project: 2 days left
    assert scan_deadlines()["reminded"] == 1
    assert scan_deadlines()["reminded"] == 0
    assert "deadline_soon" in kinds(setup["prog_user"]) and "deadline_soon" in kinds(setup["rev_user"])


def test_late_project_becomes_at_risk_and_supervisor_resumes(setup, django_capture_on_commit_callbacks):
    s = setup
    age(s, 14)  # 4 days late
    Task.objects.filter(project=s["project"]).update(updated_at=timezone.now())
    with django_capture_on_commit_callbacks(execute=True):
        result = scan_deadlines()
    assert result["late"] == 1 and result["at_risk"] == 1
    s["project"].refresh_from_db()
    assert s["project"].status == "at_risk"
    assert "project_at_risk" in kinds(s["rev_user"]) and "project_at_risk_team" in kinds(s["prog_user"])
    assert (
        Notification.objects.get(user=s["rev_user"], kind="project_at_risk").body == "متأخر 4 أيام عن الموعد."
    )

    pid = s["project"].id
    assert (
        s["prog"]("post", f"/review/projects/{pid}/resume", {"note": "اتفقنا على موعد جديد"}).status_code
        == 403
    )
    r = s["rev"]("post", f"/review/projects/{pid}/resume", {"note": "اتفقنا على موعد جديد"})
    assert r.status_code == 200 and r.json()["status"] == "in_progress"
    assert scan_deadlines()["at_risk"] == 0  # quiet days after a resume


def test_silent_project_becomes_at_risk(setup):
    age(setup, 6)  # on time, but nothing happened for 6 days
    assert scan_deadlines()["at_risk"] == 1


def test_overdue_milestone_warned_once(setup):
    age(setup, 1)
    Milestone.objects.create(
        project=setup["project"], order=1, title="الأولى", due_date=timezone.localdate() - timedelta(days=1)
    )
    assert scan_deadlines()["milestones"] == 1
    assert scan_deadlines()["milestones"] == 0


# ---------- chat ----------


def test_chat_rooms_by_role(setup, api_as):
    s = setup
    pid = s["project"].id
    assert s["client"]("get", f"/projects/{pid}/chat").json()["rooms"] == ["client"]
    assert s["prog"]("get", f"/projects/{pid}/chat").json()["rooms"] == ["team", "client"]
    assert s["client"]("post", f"/projects/{pid}/chat/team", {"body": "هلو"}).status_code == 403
    assert s["client"]("get", f"/projects/{pid}/chat/team").status_code == 403
    stranger, _ = api_as(email="x@example.com", roles=("programmer",))
    assert stranger("get", f"/projects/{pid}/chat/client").status_code == 404

    r = s["client"]("post", f"/projects/{pid}/chat/client", {"body": "  شلونكم؟  "})
    assert r.status_code == 201 and r.json()["body"] == "شلونكم؟" and r.json()["mine"] is True
    s["prog"]("post", f"/projects/{pid}/chat/team", {"body": "رسالة داخلية"})
    history = s["prog"]("get", f"/projects/{pid}/chat/client").json()
    assert [(m["author_name"], m["mine"]) for m in history] == [("العميل", False)]
    assert [m["body"] for m in s["client"]("get", f"/projects/{pid}/chat/client").json()] == ["شلونكم؟"]

    Project.objects.filter(pk=pid).update(status="closed")
    assert s["prog"]("post", f"/projects/{pid}/chat/team", {"body": "متأخر"}).status_code == 409
    assert s["prog"]("post", f"/projects/{pid}/chat/team", {"body": ""}).status_code == 422


def test_chat_is_rate_limited(setup):
    pid = setup["project"].id
    for i in range(30):
        setup["prog"]("post", f"/projects/{pid}/chat/team", {"body": f"{i}"})
    assert setup["prog"]("post", f"/projects/{pid}/chat/team", {"body": "زايد"}).status_code == 429
    assert ChatMessage.objects.count() == 30


# ---------- WebSockets ----------


def ws(path: str, user=None) -> WebsocketCommunicator:
    from django.contrib.auth.models import AnonymousUser

    comm = WebsocketCommunicator(URLRouter(websocket_urlpatterns), path)
    comm.scope["user"] = user or AnonymousUser()
    return comm


@pytest.mark.django_db(transaction=True)
async def test_ws_chat_membership_and_broadcast(setup):
    s = setup
    pid = s["project"].pk
    stranger = await sync_to_async(User.objects.create_user)(email="s@example.com", password=PASSWORD)

    denied, _ = await ws(f"/ws/projects/{pid}/chat/team/", stranger).connect()
    assert denied is False
    client_team, _ = await ws(f"/ws/projects/{pid}/chat/team/", s["client_user"]).connect()
    assert client_team is False  # the client never joins the team room

    comm = ws(f"/ws/projects/{pid}/chat/client/", s["client_user"])
    assert (await comm.connect())[0] is True
    await sync_to_async(chat.post)(s["project"], "client", s["prog_user"], "وصلت؟")
    msg = await comm.receive_json_from(timeout=2)
    assert msg["type"] == "message" and msg["message"]["body"] == "وصلت؟"
    assert msg["message"]["author_id"] == str(s["prog_user"].pk)
    await comm.disconnect()


@pytest.mark.django_db(transaction=True)
async def test_ws_notifications_live(setup):
    from apps.notifications.services import notify

    anon, _ = await ws("/ws/notifications/").connect()
    assert anon is False
    comm = ws("/ws/notifications/", setup["prog_user"])
    assert (await comm.connect())[0] is True
    await sync_to_async(notify)([setup["prog_user"]], "x", "تنبيه لحظي", url="/dashboard")
    msg = await comm.receive_json_from(timeout=2)
    assert msg["notification"]["title"] == "تنبيه لحظي" and msg["notification"]["read"] is False
    await comm.disconnect()
