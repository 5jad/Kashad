import json
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.ai import client as ai_client
from apps.ai import fake
from apps.ai.models import AIPreReview, AIUsage, AssistantMessage
from apps.ai.redact import clean
from apps.execution import github
from apps.execution.models import Milestone, Task
from apps.notifications.models import Notification
from apps.organizations.models import Organization
from apps.profiles.models import ProgrammerProfile
from apps.projects.models import Assignment, Project, ProjectReviewer, ProjectSeat

pytestmark = pytest.mark.django_db


class Recorder(fake.FakeClient):
    """The fake client, plus a record of every request and an optional scripted stop reason."""

    def __init__(self, stop_reason="end_turn"):
        super().__init__()
        self.calls = []
        self.stop_reason = stop_reason

    def _create(self, **kw):
        self.calls.append(kw)
        msg = super()._create(**kw)
        msg.stop_reason = self.stop_reason
        return msg


@pytest.fixture
def claude(monkeypatch):
    rec = Recorder()
    monkeypatch.setattr(ai_client, "enabled", lambda: True)
    monkeypatch.setattr(ai_client, "get_client", lambda: rec)
    monkeypatch.setattr(github, "enabled", lambda: True)
    monkeypatch.setattr(github, "pr_diff", lambda repo, n: fake.FAKE_DIFF + SECRET_DIFF)
    return rec


SECRET_DIFF = """diff --git a/.env b/.env
--- a/.env
+++ b/.env
@@ -0,0 +1 @@
+DATABASE_PASSWORD=hunter2hunter2
diff --git a/src/config.js b/src/config.js
--- a/src/config.js
+++ b/src/config.js
@@ -0,0 +1,2 @@
+const apiKey = "sk-ant-api03-abcdefghijklmnop";
+export const token = 'abcdef123456';
"""


@pytest.fixture
def world(api_as):
    client_call, client_user = api_as(email="client@example.com", roles=("client",), full_name="العميل")
    org = Organization.objects.get(memberships__user=client_user)
    rev_call, rev = api_as(email="rev@example.com", roles=("reviewer",), full_name="المشرف")
    project = Project.objects.create(
        category="free",
        mode="team",
        organization=org,
        created_by=client_user,
        title="Shop",
        summary="متجر",
        description="x" * 120,
        expected_duration_days=20,
        status="in_progress",
        github_repo="kashad-org/shop",
    )
    ProjectReviewer.objects.create(project=project, reviewer=rev)
    people = {}
    for i, (key, seat_title, lead) in enumerate((("lead", "قائد", True), ("dev", "فرونت إند", False))):
        call, user = api_as(email=f"{key}@example.com", roles=("programmer",), full_name=key)
        profile = ProgrammerProfile.objects.get(user=user)
        seat = ProjectSeat.objects.create(
            project=project,
            position=i,
            role_title=seat_title,
            is_lead=lead,
            weight_percent=50,
            status="filled",
        )
        Assignment.objects.create(
            project=project, seat=seat, programmer=profile, role="lead" if lead else "member"
        )
        people[key] = {"call": call, "user": user, "profile": profile}
    milestone = Milestone.objects.create(
        project=project, order=1, title="السلة", due_date=timezone.localdate() + timedelta(days=7)
    )
    task = Task.objects.create(
        project=project, milestone=milestone, number=1, title="حساب المجموع", status="in_progress"
    )
    task.assignees.set([people["dev"]["profile"]])
    return {
        "project": project,
        "milestone": milestone,
        "task": task,
        "people": people,
        "rev": rev_call,
        "client": client_call,
        "dev": people["dev"]["call"],
        "lead": people["lead"]["call"],
        "dev_user": people["dev"]["user"],
    }


def submit(world, url="https://github.com/kashad-org/shop/pull/3"):
    return world["dev"]("post", f"/tasks/{world['task'].pk}/submit", {"pr_url": url, "note": ""})


# ---------- redaction ----------


def test_secret_files_and_values_never_leave():
    diff, skipped = clean(fake.FAKE_DIFF + SECRET_DIFF)
    assert skipped == [".env"]
    assert "hunter2" not in diff and "sk-ant-api03" not in diff and "abcdef123456" not in diff
    assert "[REDACTED]" in diff and "export function total" in diff


# ---------- pre-review ----------


def test_submitted_pr_gets_a_pre_review(world, claude, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        assert submit(world).status_code == 200
    review = AIPreReview.objects.get(task=world["task"])
    assert (review.status, review.verdict, review.round) == ("done", "needs_changes", 1)
    assert [f["severity"] for f in review.findings] == ["major", "minor"]
    assert review.severity_max == "major" and review.skipped_files == [".env"]
    # What went to Claude: the task as data, the cleaned diff, a cached system prompt, the fallback beta.
    (call,) = claude.calls
    sent = call["messages"][0]["content"]
    assert "<task>" in sent and "hunter2" not in sent and "sk-ant-api03" not in sent
    assert call["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert call["fallbacks"] == "default" and call["model"] == "claude-sonnet-5-5"
    usage = AIUsage.objects.get(kind="pre_review")
    assert usage.input_tokens == 1200 and usage.cost_usd > 0
    assert Notification.objects.filter(user=world["dev_user"], kind="ai_review").exists()

    out = world["rev"]("get", f"/tasks/{world['task'].pk}/ai-reviews").json()
    assert out[0]["findings"][0]["title"] == "المجموع يتجاهل الكمية"
    assert world["client"]("get", f"/tasks/{world['task'].pk}/ai-reviews").status_code == 403


def test_pr_outside_the_project_repo_is_not_fetched(world, claude, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        submit(world, "https://github.com/someone-else/other/pull/1")
    review = AIPreReview.objects.get(task=world["task"])
    assert (review.status, review.error) == ("skipped", "pr_outside_repo")
    assert claude.calls == []


def test_refusal_fails_cleanly_and_can_be_retried(world, claude, django_capture_on_commit_callbacks):
    claude.stop_reason = "refusal"
    with django_capture_on_commit_callbacks(execute=True):
        submit(world)
    review = AIPreReview.objects.get(task=world["task"])
    assert (review.status, review.error) == ("failed", "refused")
    assert AIUsage.objects.get().ok is False
    claude.stop_reason = "end_turn"
    r = world["dev"]("post", f"/tasks/{world['task'].pk}/ai-reviews/retry")
    assert r.status_code == 200
    review.refresh_from_db()
    assert review.status == "done"


def test_no_key_means_no_pre_review(world, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        submit(world)
    assert not AIPreReview.objects.exists()
    assert world["dev"]("get", "/ai/status").json() == {"enabled": False}


# ---------- task draft ----------


def test_draft_for_supervisor_and_lead_only(world, claude):
    url = f"/projects/{world['project'].pk}/tasks/ai-draft"
    body = {"milestone_id": str(world["milestone"].pk), "notes": "ركز على السلة"}
    assert world["dev"]("post", url, body).status_code == 403
    r = world["lead"]("post", url, body)
    assert r.status_code == 200
    data = r.json()
    assert [t["seat"] for t in data["tasks"]] == ["فرونت إند", "", ""]  # unknown seat titles are dropped
    assert data["notes"]
    assert "حساب المجموع" in claude.calls[0]["messages"][0]["content"]  # existing tasks are listed
    assert Task.objects.count() == 1  # a draft creates nothing
    assert world["rev"]("post", url, body).status_code == 200


def test_draft_without_key(world):
    url = f"/projects/{world['project'].pk}/tasks/ai-draft"
    r = world["rev"]("post", url, {"milestone_id": str(world["milestone"].pk)})
    assert r.status_code == 503


# ---------- assistant ----------


def _stream_text(resp) -> str:
    return b"".join(resp.streaming_content).decode()


def test_assistant_streams_and_remembers(world, claude, settings):
    url = f"/tasks/{world['task'].pk}/assistant"
    assert world["lead"]("post", url, {"message": "شلون أسويها؟"}).status_code == 403  # not assigned
    r = world["dev"]("post", url, {"message": "ليش يطلعلي undefined؟"})
    assert r.status_code == 200 and r["Content-Type"].startswith("text/plain")
    assert "console.log" in _stream_text(r)
    msgs = list(AssistantMessage.objects.values_list("role", flat=True))
    assert msgs == ["user", "assistant"]
    hist = world["dev"]("get", url).json()
    assert hist["used"] == 1 and hist["left"] == settings.AI_ASSISTANT_DAILY_LIMIT - 1
    assert [m["role"] for m in hist["messages"]] == ["user", "assistant"]

    settings.AI_ASSISTANT_DAILY_LIMIT = 1
    assert world["dev"]("post", url, {"message": "سؤال ثاني"}).status_code == 429


def test_assistant_refusal_is_explained(world, claude, monkeypatch):
    class RefusingStream(fake._Stream):
        def get_final_message(self):
            msg = super().get_final_message()
            msg.stop_reason = "refusal"
            return msg

    claude.messages = SimpleNamespace(stream=lambda **kw: RefusingStream(kw["model"]))
    r = world["dev"]("post", f"/tasks/{world['task'].pk}/assistant", {"message": "اكتبلي الحل كامل"})
    assert "اسأل مشرفك" in _stream_text(r)


# ---------- metrics ----------


def test_metrics_report_ai_cost(world, claude, api_as):
    list(world["dev"]("post", f"/tasks/{world['task'].pk}/assistant", {"message": "سؤال؟"}).streaming_content)
    admin_call, _ = api_as(email="admin@example.com", roles=(), is_staff=True)
    ai = admin_call("get", "/admin/metrics").json()["now"]["ai"]
    assert ai["requests_30d"] >= 1 and ai["by_kind"]["assistant"]["requests"] >= 1
    assert json.dumps(ai)
