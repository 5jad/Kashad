"""Skill requests and tracks (design 5.10)."""

from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.core.audit import audit
from apps.core.errors import ApiError
from apps.notifications.services import notify
from apps.profiles.models import ProgrammerProfile, ProgrammerSkill, ProgrammerStatus, SkillSource
from apps.projects.models import Assignment, AssignmentStatus, Category, Project, ProjectStatus

from .models import (
    EnrollmentStatus,
    SkillRequest,
    SkillRequestStatus,
    Track,
    TrackEnrollment,
    TrackProject,
    TrackStatus,
)

SEATS_PER_HIRE = 3
FIRST_LOOK_DAYS = 30
OPEN_FOR_ENROLLMENT = {TrackStatus.ENROLLING, TrackStatus.RUNNING}
TRACK_PROJECT_CATEGORIES = {Category.TRAINING, Category.FREE}
LIVE_ENROLLMENT = {EnrollmentStatus.ENROLLED, EnrollmentStatus.WAITLISTED}


def _org_users(org) -> list:
    return [m.user for m in org.memberships.select_related("user")]


# ---------- skill requests ----------


def decide_request(req: SkillRequest, actor, *, approve: bool, note: str, request=None) -> SkillRequest:
    req.admin_note = note
    req.save(update_fields=["admin_note", "updated_at"])
    req.transition(SkillRequestStatus.APPROVED if approve else SkillRequestStatus.REJECTED, actor=actor)
    audit("skill_request.decide", actor=actor, target=req, data={"approve": approve}, request=request)
    notify(
        _org_users(req.organization),
        "skill_request_decision",
        f"طلب المهارة «{req.role_title}» {'انقبل' if approve else 'انرفض'}",
        note or ("راح نجهز مسار يناسبه ونبلغكم." if approve else ""),
        "/org/talent",
    )
    return req


@transaction.atomic
def attach_requests(track: Track, requests: list[SkillRequest], actor) -> None:
    for req in requests:
        if req.status != SkillRequestStatus.APPROVED:
            raise ApiError(409, "request_not_approved", f"الطلب «{req.role_title}» لازم يكون مقبول أولاً.")
        req.track = track
        req.save(update_fields=["track", "updated_at"])
        req.transition(SkillRequestStatus.MERGED, actor=actor)
        notify(
            _org_users(req.organization),
            "skill_request_decision",
            f"طلبكم «{req.role_title}» صار ضمن مسار «{track.title}»",
            "تقدرون تتابعون المسار ومرشحيه من صفحة المواهب.",
            "/org/talent",
        )


def seats_for(requests: list[SkillRequest]) -> int:
    return max(1, sum(r.expected_hires for r in requests) * SEATS_PER_HIRE)


def add_project(track: Track, project: Project, order: int) -> TrackProject:
    if track.status not in {TrackStatus.DESIGNING, TrackStatus.ENROLLING}:
        raise ApiError(409, "track_locked", "ما تكدر تغير مشاريع مسار بدأ.")
    if project.category not in TRACK_PROJECT_CATEGORIES:
        raise ApiError(422, "project_not_allowed", "مشاريع المسار لازم تكون تدريبية أو مجانية.")
    if project.status in {ProjectStatus.CLOSED, ProjectStatus.CANCELLED, ProjectStatus.REJECTED}:
        raise ApiError(422, "project_not_allowed", "المشروع منتهي.")
    link, _ = TrackProject.objects.update_or_create(track=track, project=project, defaults={"order": order})
    return link


def set_status(track: Track, to: str, actor, request=None) -> Track:
    if to == TrackStatus.ENROLLING and not track.track_projects.exists():
        raise ApiError(409, "track_empty", "أضف مشروع واحد على الأقل قبل فتح التسجيل.")
    if to == TrackStatus.COMPLETED:
        now = timezone.now()
        track.completed_at = now
        track.first_look_until = now + timedelta(days=FIRST_LOOK_DAYS)
        track.save(update_fields=["completed_at", "first_look_until", "updated_at"])
    track.transition(to, actor=actor)
    audit("track.status", actor=actor, target=track, data={"to": to}, request=request)
    if to == TrackStatus.COMPLETED:
        for req in track.skill_requests.select_related("organization"):
            notify(
                _org_users(req.organization),
                "track_completed",
                f"مسار «{track.title}» خلص",
                f"عندكم {FIRST_LOOK_DAYS} يوم تشوفون خريجيه قبل غيركم.",
                "/org/talent",
            )
    return track


# ---------- enrollment ----------


def taken_seats(track: Track) -> int:
    return track.enrollments.filter(
        status__in=[EnrollmentStatus.ENROLLED, EnrollmentStatus.COMPLETED]
    ).count()


ENROLL_BLOCKS = {
    "track_closed": "التسجيل بهالمسار مسكّر.",
    "inactive": "حسابك لازم يكون نشط (اجتياز تقييم التسجيل).",
    "already_enrolled": "أنت مسجّل بهالمسار.",
    "dropped_before": "انسحبت من هالمسار قبل؛ ما ترجع إله.",
    "another_track": "أنت مسجّل بمسار ثاني؛ خلّصه أو انسحب منه أول.",
}


def enroll_blocks(profile: ProgrammerProfile, track: Track) -> list[str]:
    errors = []
    if track.status not in OPEN_FOR_ENROLLMENT:
        errors.append("track_closed")
    if profile.status != ProgrammerStatus.ACTIVE:
        errors.append("inactive")
    mine = track.enrollments.filter(programmer=profile).first()
    if mine is not None:
        errors.append("dropped_before" if mine.status == EnrollmentStatus.DROPPED else "already_enrolled")
    elif TrackEnrollment.objects.filter(
        programmer=profile, status__in=LIVE_ENROLLMENT, track__status__in=OPEN_FOR_ENROLLMENT
    ).exists():
        errors.append("another_track")
    return errors


@transaction.atomic
def enroll(profile: ProgrammerProfile, track: Track, request=None) -> TrackEnrollment:
    track = Track.objects.select_for_update().get(pk=track.pk)
    blocks = enroll_blocks(profile, track)
    if blocks:
        raise ApiError(409, blocks[0], ENROLL_BLOCKS[blocks[0]], {"reasons": blocks})
    full = taken_seats(track) >= track.seats
    e = TrackEnrollment.objects.create(
        track=track,
        programmer=profile,
        status=EnrollmentStatus.WAITLISTED if full else EnrollmentStatus.ENROLLED,
    )
    audit("track.enroll", actor=profile.user, target=e, data={"status": e.status}, request=request)
    return e


@transaction.atomic
def drop(enrollment: TrackEnrollment, request=None) -> TrackEnrollment:
    if enrollment.status not in LIVE_ENROLLMENT:
        raise ApiError(409, "not_enrolled", "أنت مو مسجّل بهالمسار.")
    was_seated = enrollment.status == EnrollmentStatus.ENROLLED
    enrollment.status = EnrollmentStatus.DROPPED
    enrollment.save(update_fields=["status", "updated_at"])
    audit("track.drop", actor=enrollment.programmer.user, target=enrollment, request=request)
    if was_seated:
        promote_waitlist(enrollment.track)
    return enrollment


def promote_waitlist(track: Track) -> None:
    free = track.seats - taken_seats(track)
    for e in track.enrollments.filter(status=EnrollmentStatus.WAITLISTED).select_related("programmer__user")[
        : max(free, 0)
    ]:
        e.status = EnrollmentStatus.ENROLLED
        e.save(update_fields=["status", "updated_at"])
        notify(
            [e.programmer.user],
            "track_seat",
            f"انفتحلك مقعد بمسار «{track.title}»",
            "طلعت من قائمة الانتظار. قدّم على مشاريع المسار.",
            f"/tracks/{track.pk}",
        )


def is_track_only(project: Project, profile: ProgrammerProfile) -> bool:
    """A project inside a live track takes applications from that track's seated programmers only."""
    live = TrackProject.objects.filter(project=project, track__status__in=OPEN_FOR_ENROLLMENT)
    if not live.exists():
        return False
    return not TrackEnrollment.objects.filter(
        track__in=live.values("track"), programmer=profile, status=EnrollmentStatus.ENROLLED
    ).exists()


def progress_of(enrollment: TrackEnrollment) -> tuple[int, int]:
    project_ids = list(enrollment.track.track_projects.values_list("project_id", flat=True))
    done = (
        Assignment.objects.filter(
            programmer=enrollment.programmer, project_id__in=project_ids, status=AssignmentStatus.COMPLETED
        )
        .values("project_id")
        .distinct()
        .count()
    )
    return done, len(project_ids)


@transaction.atomic
def refresh_completion(profile: ProgrammerProfile) -> list[TrackEnrollment]:
    """Called when a project closes: finishing every project of a track completes it."""
    finished = []
    for e in TrackEnrollment.objects.filter(
        programmer=profile, status=EnrollmentStatus.ENROLLED
    ).select_related("track"):
        done, total = progress_of(e)
        if total == 0 or done < total:
            continue
        e.status, e.completed_at = EnrollmentStatus.COMPLETED, timezone.now()
        e.save(update_fields=["status", "completed_at", "updated_at"])
        for tech in e.track.technologies.all():
            ProgrammerSkill.objects.update_or_create(
                programmer=profile, technology=tech, source=SkillSource.TRACK, defaults={"score": 0.8}
            )
        notify(
            [profile.user],
            "track_completed",
            f"كملت مسار «{e.track.title}» 🎉",
            "صرت ضمن المرشحين للشركات اللي طلبت المسار.",
            f"/tracks/{e.track_id}",
        )
        finished.append(e)
    return finished
