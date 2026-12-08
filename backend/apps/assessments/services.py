"""Assessment rules. Kept out of the API layer so later sprints (Celery, admin) can reuse them."""

import random
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.catalog.models import Technology
from apps.core.audit import audit
from apps.core.errors import ApiError
from apps.profiles.models import ProgrammerProfile, ProgrammerSkill, ProgrammerStatus, SkillSource

from .models import Assessment, AssessmentKind, AssessmentSkillScore, AssessmentTask, AttemptStatus

SUBMIT_GRACE = timedelta(minutes=2)


def expire_overdue(qs=None) -> int:
    """Close attempts whose deadline (plus grace) has passed. Safe to call often."""
    qs = qs if qs is not None else Assessment.objects.all()
    count = 0
    for attempt in qs.filter(status=AttemptStatus.IN_PROGRESS, deadline_at__lt=timezone.now() - SUBMIT_GRACE):
        attempt.transition(AttemptStatus.EXPIRED, reason="deadline passed")
        count += 1
    return count


def retry_available_at(profile: ProgrammerProfile, kind: str):
    """When a failed or expired attempt allows the next one (None = now)."""
    last = (
        profile.assessments.filter(kind=kind)
        .filter(Q(status=AttemptStatus.EXPIRED) | Q(status=AttemptStatus.GRADED, passed=False))
        .order_by("-started_at")
        .first()
    )
    if last is None:
        return None
    ended = last.graded_at or last.deadline_at
    available = ended + timedelta(days=settings.ASSESSMENT_RETRY_DAYS)
    return available if available > timezone.now() else None


def start(profile: ProgrammerProfile, kind: str, *, request=None) -> Assessment:
    expire_overdue(profile.assessments.all())

    if kind == AssessmentKind.ENTRY:
        if profile.status != ProgrammerStatus.ASSESSMENT_PENDING:
            raise ApiError(400, "already_assessed", "اجتزت تقييم التسجيل مسبقاً.")
    elif kind == AssessmentKind.GIT:
        if profile.status != ProgrammerStatus.ACTIVE:
            raise ApiError(400, "entry_required", "لازم تجتاز تقييم التسجيل أول.")
        if profile.git_assessment_passed:
            raise ApiError(400, "already_assessed", "اجتزت تقييم Git مسبقاً.")

    if profile.assessments.filter(kind=kind, status=AttemptStatus.SUBMITTED).exists():
        raise ApiError(400, "awaiting_grading", "محاولتك السابقة بانتظار التصحيح.")
    if when := retry_available_at(profile, kind):
        raise ApiError(
            400, "retry_later", "تكدر تعيد التقييم بعد فترة الانتظار.", {"retry_at": when.isoformat()}
        )

    open_attempt = profile.assessments.filter(kind=kind, status=AttemptStatus.IN_PROGRESS).first()
    if open_attempt:  # resuming shows the same task; it never draws a new one
        return open_attempt

    tasks = list(AssessmentTask.objects.filter(kind=kind, is_active=True))
    if not tasks:
        raise ApiError(503, "no_tasks", "ماكو تحديات متاحة حالياً. حاول لاحقاً.")
    task = random.choice(tasks)
    now = timezone.now()
    try:
        with transaction.atomic():
            attempt = Assessment.objects.create(
                programmer=profile,
                kind=kind,
                task=task,
                started_at=now,
                deadline_at=now + timedelta(minutes=task.time_limit_minutes),
            )
    except IntegrityError:  # double click: another request opened it first
        return profile.assessments.get(kind=kind, status=AttemptStatus.IN_PROGRESS)
    audit("assessment.started", actor=profile.user, target=attempt, data={"kind": kind}, request=request)
    return attempt


def submit(attempt: Assessment, *, answer_text: str, repo_url: str, request=None) -> Assessment:
    if attempt.status != AttemptStatus.IN_PROGRESS:
        raise ApiError(400, "not_open", "هذه المحاولة مغلقة.")
    if timezone.now() > attempt.deadline_at + SUBMIT_GRACE:
        attempt.transition(AttemptStatus.EXPIRED, reason="submitted after deadline")
        raise ApiError(400, "deadline_passed", "انتهى وقت التقييم.")
    attempt.answer_text, attempt.repo_url, attempt.submitted_at = answer_text, repo_url, timezone.now()
    attempt.save(update_fields=["answer_text", "repo_url", "submitted_at", "updated_at"])
    attempt.transition(AttemptStatus.SUBMITTED, actor=attempt.programmer.user)
    return attempt


@transaction.atomic
def grade(
    attempt: Assessment, *, reviewer, score: int, feedback: str, skills: dict[str, float], request=None
):
    if attempt.status != AttemptStatus.SUBMITTED:
        raise ApiError(400, "not_submitted", "المحاولة مو بانتظار التصحيح.")
    if attempt.programmer.user_id == reviewer.pk:
        raise ApiError(403, "own_attempt", "ما تكدر تصحح تقييمك.")
    techs = {t.slug: t for t in Technology.objects.filter(slug__in=skills.keys(), is_active=True)}
    if missing := sorted(set(skills) - techs.keys()):
        raise ApiError(422, "unknown_technology", "تقنية غير معروفة.", {"technologies": missing})

    attempt.score = score
    attempt.passed = score >= settings.ASSESSMENT_PASS_MARK
    attempt.feedback = feedback
    attempt.reviewed_by = reviewer
    attempt.graded_at = timezone.now()
    attempt.save(update_fields=["score", "passed", "feedback", "reviewed_by", "graded_at", "updated_at"])
    attempt.transition(AttemptStatus.GRADED, actor=reviewer)

    profile = attempt.programmer
    for slug, value in skills.items():
        AssessmentSkillScore.objects.create(assessment=attempt, technology=techs[slug], score=value)
        ProgrammerSkill.objects.update_or_create(
            programmer=profile,
            technology=techs[slug],
            source=SkillSource.ASSESSMENT,
            defaults={"score": value},
        )

    if attempt.passed:
        if attempt.kind == AssessmentKind.ENTRY and profile.status == ProgrammerStatus.ASSESSMENT_PENDING:
            profile.transition(ProgrammerStatus.ACTIVE, actor=reviewer, reason="entry assessment passed")
        elif attempt.kind == AssessmentKind.GIT:
            profile.git_assessment_passed = True
            profile.save(update_fields=["git_assessment_passed", "updated_at"])

    audit(
        "assessment.graded",
        actor=reviewer,
        target=attempt,
        data={"score": score, "passed": attempt.passed, "kind": attempt.kind},
        request=request,
    )
    return attempt
