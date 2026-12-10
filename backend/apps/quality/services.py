"""Reviewer quality control (design §8.5): sampled audits, a quality score, and a watch list."""

import secrets

from django.conf import settings
from django.db import transaction
from django.db.models import Avg, Count, Q
from django.utils import timezone

from apps.core.audit import audit
from apps.core.errors import ApiError
from apps.execution.models import Review

from .models import AuditReason, ReviewAudit, ReviewerStats

NEW_REVIEWER_AUDITS = 5  # the first approvals of every reviewer are all audited
SAMPLE_RATE = 0.20
SAMPLE_FLOOR = 0.10  # never audit less than this, whatever the platform size
REVIEW_POINTS = 15  # earned (or lost) per audited approval
MIN_AUDITS_FOR_WATCH = 5
WEIGHTS = {"audit": 0.60, "client": 0.25, "disputes": 0.15}


def _threshold(name: str, default: float) -> float:
    return float(getattr(settings, name, default))


def _random() -> float:
    return secrets.SystemRandom().random()


def stats_for(user) -> ReviewerStats:
    stats, _ = ReviewerStats.objects.get_or_create(reviewer=user)
    return stats


def audit_rate(stats: ReviewerStats) -> float:
    return max(
        SAMPLE_FLOOR, stats.audit_rate_override if stats.audit_rate_override is not None else SAMPLE_RATE
    )


def maybe_sample(review: Review) -> ReviewAudit | None:
    """Called for each approval. Decides whether an admin re-checks it."""
    if review.decision != Review.Decision.APPROVED or hasattr(review, "audit"):
        return None
    stats = stats_for(review.reviewer)
    earlier = Review.objects.filter(reviewer=review.reviewer, decision=Review.Decision.APPROVED).exclude(
        pk=review.pk
    )
    if earlier.count() < NEW_REVIEWER_AUDITS:
        reason = AuditReason.NEW_REVIEWER
    elif stats.suspended_at is not None:
        reason = AuditReason.UNDER_WATCH
    elif _random() < audit_rate(stats):
        reason = AuditReason.RANDOM_SAMPLE
    else:
        reason = None
    ReviewerStats.objects.filter(pk=stats.pk).update(approvals_count=earlier.count() + 1)
    if reason is None:
        return None
    return ReviewAudit.objects.create(review=review, selected_reason=reason)


@transaction.atomic
def decide(audit_row: ReviewAudit, auditor, *, agrees: bool, notes: str, request=None) -> ReviewAudit:
    audit_row = (
        ReviewAudit.objects.select_for_update().select_related("review__reviewer").get(pk=audit_row.pk)
    )
    if audit_row.decided_at:
        raise ApiError(409, "already_decided", "هذا التدقيق انحسم.")
    reviewer = audit_row.review.reviewer
    if reviewer.pk == auditor.pk:
        raise ApiError(403, "own_review", "ما تكدر تدقق مراجعتك.")
    if not agrees and len(notes.strip()) < 10:
        raise ApiError(422, "notes_required", "اكتب ليش ما توافق على الاعتماد.")
    audit_row.auditor, audit_row.agrees, audit_row.notes = auditor, agrees, notes.strip()
    audit_row.decided_at = timezone.now()
    audit_row.save()

    profile = getattr(reviewer, "programmer_profile", None)
    if profile is not None:
        from apps.progress.models import PointsEntry, PointsKind
        from apps.progress.services import refresh_total

        PointsEntry.objects.create(
            programmer=profile,
            kind=PointsKind.REVIEW if agrees else PointsKind.REVIEW_PENALTY,
            points=REVIEW_POINTS if agrees else -REVIEW_POINTS,
            project=audit_row.review.project,
            note="تدقيق مراجعة: " + ("اجتازت" if agrees else "ما اجتازت"),
        )
        refresh_total(profile)

    from apps.notifications.services import notify

    notify(
        [reviewer],
        "audit_result",
        "نتيجة تدقيق مراجعتك: " + ("موافق ✓" if agrees else "غير موافق"),
        notes.strip()[:500] or audit_row.review.project.title,
        "/review/stats",
        project=str(audit_row.review.project_id),
    )
    recompute(reviewer)
    audit("review.audit", actor=auditor, target=audit_row, data={"agrees": agrees}, request=request)
    return audit_row


def _score(agree_rate, client_avg, disputes_lost: int) -> float | None:
    parts = {"disputes": max(0.0, 1 - 0.25 * disputes_lost)}
    if agree_rate is not None:
        parts["audit"] = agree_rate
    if client_avg is not None:
        parts["client"] = client_avg / 5
    if len(parts) == 1 and disputes_lost == 0:
        return None  # nothing measured yet
    weight = sum(WEIGHTS[k] for k in parts)
    return round(100 * sum(WEIGHTS[k] * v for k, v in parts.items()) / weight, 1)


def recompute(reviewer) -> ReviewerStats:
    from apps.progress.models import Rating, RatingDirection

    stats = stats_for(reviewer)
    audits = ReviewAudit.objects.filter(review__reviewer=reviewer, decided_at__isnull=False).aggregate(
        n=Count("id"), agreed=Count("id", filter=Q(agrees=True))
    )
    stats.audited_count = audits["n"]
    stats.audit_agree_rate = round(audits["agreed"] / audits["n"], 3) if audits["n"] else None
    stats.approvals_count = Review.objects.filter(
        reviewer=reviewer, decision=Review.Decision.APPROVED
    ).count()
    stats.avg_client_rating = Rating.objects.filter(
        project__reviewer_link__reviewer=reviewer, direction=RatingDirection.CLIENT_TO_PROGRAMMER
    ).aggregate(a=Avg("quality"))["a"]
    try:
        from apps.disputes.models import Dispute

        stats.disputes_lost = Dispute.objects.filter(
            project__reviewer_link__reviewer=reviewer, status="resolved", against="reviewer"
        ).count()
    except ImportError:  # pragma: no cover
        stats.disputes_lost = 0
    stats.quality_score = _score(stats.audit_agree_rate, stats.avg_client_rating, stats.disputes_lost)

    minimum = _threshold("REVIEWER_QUALITY_MIN", 70)
    recover = _threshold("REVIEWER_QUALITY_RECOVER", 75)
    changed = None
    if (
        stats.suspended_at is None
        and stats.quality_score is not None
        and stats.audited_count >= MIN_AUDITS_FOR_WATCH
        and stats.quality_score < minimum
    ):
        stats.suspended_at, stats.audit_rate_override, changed = timezone.now(), 1.0, "suspended"
    elif (
        stats.suspended_at is not None and stats.quality_score is not None and stats.quality_score >= recover
    ):
        stats.suspended_at, stats.audit_rate_override, changed = None, None, "restored"
    stats.save()

    if changed:
        from apps.notifications.events import admins
        from apps.notifications.services import notify

        if changed == "suspended":
            notify(
                [reviewer, *admins()],
                "reviewer_suspended",
                f"المراجع {reviewer.full_name} صار تحت تدقيق كامل",
                f"درجة الجودة {stats.quality_score} أقل من {minimum:g}. ما ينسند إله مشروع جديد، "
                "وكل اعتماداته تتدقق لحد ما تتحسن.",
                "/review/stats",
            )
        else:
            notify(
                [reviewer, *admins()],
                "reviewer_restored",
                f"المراجع {reviewer.full_name} رجع طبيعي",
                f"درجة الجودة صارت {stats.quality_score}.",
                "/review/stats",
            )
    return stats


def can_take_projects(user) -> bool:
    stats = ReviewerStats.objects.filter(reviewer=user).first()
    return stats is None or stats.suspended_at is None
