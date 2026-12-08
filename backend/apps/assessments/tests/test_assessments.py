from datetime import timedelta

import pytest
from django.core.management import call_command
from django.utils import timezone

from apps.assessments.models import Assessment, AssessmentTask
from apps.core.models import AuditLog
from apps.profiles.models import ProgrammerSkill

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def tasks():
    call_command("seed_assessment_tasks", verbosity=0)


@pytest.fixture
def programmer(api_as):
    return api_as(email="prog@example.com", roles=("programmer",))


@pytest.fixture
def reviewer(api_as):
    return api_as(email="rev@example.com", roles=("reviewer",))


def start_and_submit(call, kind="entry"):
    attempt = call("post", "/me/assessments", {"kind": kind}).json()
    resp = call(
        "post",
        f"/me/assessments/{attempt['id']}/submit",
        {"answer_text": "استخدمت Django", "repo_url": "https://github.com/x/todo"},
    )
    assert resp.status_code == 200, resp.content
    return attempt["id"]


def grade(call, attempt_id, score, skills=()):
    return call(
        "post",
        f"/review/assessments/{attempt_id}/grade",
        {"score": score, "feedback": "شغل مرتب وواضح.", "skills": list(skills)},
    )


def test_start_returns_task_and_resume_returns_same(programmer):
    call, _ = programmer
    first = call("post", "/me/assessments", {"kind": "entry"})
    assert first.status_code == 200
    body = first.json()
    assert body["status"] == "in_progress" and body["task"]["instructions"]
    assert call("post", "/me/assessments", {"kind": "entry"}).json()["id"] == body["id"]
    assert Assessment.objects.count() == 1


def test_task_hidden_after_submit(programmer):
    call, _ = programmer
    start_and_submit(call)
    state = call("get", "/me/assessments/entry").json()
    assert state["current"]["status"] == "submitted"
    assert state["current"]["task"] is None
    assert state["can_start"] is False and state["reason"] == "awaiting_grading"


def test_pass_activates_profile_and_records_skills(programmer, reviewer):
    call, user = programmer
    attempt_id = start_and_submit(call)
    rcall, _ = reviewer
    resp = grade(rcall, attempt_id, 75, [{"technology": "django", "score": 0.7}])
    assert resp.status_code == 200, resp.content
    assert resp.json()["passed"] is True
    user.programmer_profile.refresh_from_db()
    assert user.programmer_profile.status == "active"
    skill = ProgrammerSkill.objects.get(programmer=user.programmer_profile, source="assessment")
    assert (skill.technology.slug, skill.score) == ("django", 0.7)
    assert AuditLog.objects.filter(action="assessment.graded").exists()
    state = call("get", "/me/assessments/entry").json()
    assert state["passed"] is True and state["reason"] == "already_passed"
    assert call("post", "/me/assessments", {"kind": "entry"}).json()["code"] == "already_assessed"


def test_fail_starts_cooldown(programmer, reviewer):
    call, user = programmer
    attempt_id = start_and_submit(call)
    assert grade(reviewer[0], attempt_id, 40).json()["passed"] is False
    user.programmer_profile.refresh_from_db()
    assert user.programmer_profile.status == "assessment_pending"
    resp = call("post", "/me/assessments", {"kind": "entry"})
    assert resp.json()["code"] == "retry_later"
    assert call("get", "/me/assessments/entry").json()["retry_at"]

    Assessment.objects.filter(pk=attempt_id).update(graded_at=timezone.now() - timedelta(days=15))
    assert call("post", "/me/assessments", {"kind": "entry"}).status_code == 200


def test_late_submit_expires_and_counts_as_attempt(programmer):
    call, _ = programmer
    attempt = call("post", "/me/assessments", {"kind": "entry"}).json()
    Assessment.objects.filter(pk=attempt["id"]).update(deadline_at=timezone.now() - timedelta(minutes=5))
    resp = call("post", f"/me/assessments/{attempt['id']}/submit", {"answer_text": "late"})
    assert resp.json()["code"] == "deadline_passed"
    assert Assessment.objects.get(pk=attempt["id"]).status == "expired"
    assert call("post", "/me/assessments", {"kind": "entry"}).json()["code"] == "retry_later"


def test_overdue_attempt_expires_on_read(programmer):
    call, _ = programmer
    attempt = call("post", "/me/assessments", {"kind": "entry"}).json()
    Assessment.objects.filter(pk=attempt["id"]).update(deadline_at=timezone.now() - timedelta(minutes=5))
    state = call("get", "/me/assessments/entry").json()
    assert state["current"] is None and state["history"][0]["status"] == "expired"


def test_cannot_submit_someone_elses_attempt(programmer, api_as):
    call, _ = programmer
    attempt = call("post", "/me/assessments", {"kind": "entry"}).json()
    other_call, _ = api_as(email="other@example.com", roles=("programmer",))
    resp = other_call("post", f"/me/assessments/{attempt['id']}/submit", {"answer_text": "x"})
    assert resp.status_code == 404


def test_review_requires_reviewer_role(programmer):
    call, _ = programmer
    assert call("get", "/review/assessments").status_code == 403


def test_reviewer_cannot_grade_own_attempt(api_as):
    call, _user = api_as(email="both@example.com", roles=("programmer", "reviewer"))
    attempt_id = start_and_submit(call)
    assert call("get", "/review/assessments").json() == []  # own attempts are not in the queue
    assert grade(call, attempt_id, 90).json()["code"] == "own_attempt"


def test_review_queue_and_unknown_skill(programmer, reviewer):
    call, _ = programmer
    attempt_id = start_and_submit(call)
    rcall, _ = reviewer
    queue = rcall("get", "/review/assessments").json()
    assert [a["id"] for a in queue] == [attempt_id]
    assert queue[0]["grading_notes"]  # reviewers see the grading guide
    resp = grade(rcall, attempt_id, 80, [{"technology": "nope", "score": 0.5}])
    assert resp.status_code == 422
    assert Assessment.objects.get(pk=attempt_id).status == "submitted"  # nothing half-saved


def test_git_requires_entry_then_sets_flag(programmer, reviewer):
    call, user = programmer
    assert call("post", "/me/assessments", {"kind": "git"}).json()["code"] == "entry_required"
    grade(reviewer[0], start_and_submit(call), 70)
    assert grade(reviewer[0], start_and_submit(call, "git"), 65).json()["passed"] is True
    user.programmer_profile.refresh_from_db()
    assert user.programmer_profile.git_assessment_passed is True


def test_no_active_tasks(programmer):
    AssessmentTask.objects.update(is_active=False)
    call, _ = programmer
    assert call("post", "/me/assessments", {"kind": "entry"}).status_code == 503
