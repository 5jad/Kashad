"""Candidates, engagement requests and hires (design 5.11, 8.6, 8.7)."""

import hashlib
import hmac
from datetime import timedelta

from django.conf import settings
from django.core import signing
from django.db import transaction
from django.db.models import Avg, Q
from django.utils import timezone

from apps.core import ratelimit
from apps.core.audit import audit
from apps.core.errors import ApiError
from apps.notifications.events import admins
from apps.notifications.services import notify
from apps.organizations.models import Organization, OrganizationMember
from apps.profiles.models import Level, ProgrammerProfile, ProgrammerSkill, ProgrammerStatus, SkillSource
from apps.progress.models import Certificate
from apps.projects.models import Assignment, AssignmentStatus, LeaveReason, Mode, PricingConfig
from apps.projects.services import skill_match
from apps.tracks.models import EnrollmentStatus, SkillRequestStatus, Track, TrackEnrollment

from .models import (
    CandidateView,
    EngagementRequest,
    EngagementStatus,
    Hire,
    HireSource,
    HireStatus,
    ViewContext,
)

ENGAGEMENT_DAYS = 7
FEE_DUE_DAYS = 30
GUARANTEE_DAYS = 60
LEVEL_NORM = {Level.BEGINNER: 0.0, Level.EXPERIENCED: 0.5, Level.TRUSTED: 1.0}
LEVEL_MULTIPLIER = {Level.BEGINNER: 100, Level.EXPERIENCED: 150, Level.TRUSTED: 200}  # percent
COUNTED_HIRES = [
    HireStatus.FEE_DUE,
    HireStatus.FEE_PAID,
    HireStatus.REPLACEMENT_REQUESTED,
    HireStatus.REPLACED,
]
SEARCH_LIMIT = 30
TOKEN_SALT = "kashad.candidate"


def org_users(org: Organization) -> list:
    return [m.user for m in org.memberships.select_related("user")]


def membership(user, org_id) -> OrganizationMember:
    m = (
        OrganizationMember.objects.select_related("organization")
        .filter(user=user, organization_id=org_id)
        .first()
    )
    if m is None:
        raise ApiError(404, "not_found", "المنظمة غير موجودة.")
    return m


# ---------- anonymous candidates ----------


def token_for(org: Organization, profile: ProgrammerProfile) -> str:
    """Opaque per-company handle: the same programmer gets a different token for each company."""
    return signing.dumps({"o": str(org.pk), "p": str(profile.pk)}, salt=TOKEN_SALT)


def label_for(org: Organization, profile: ProgrammerProfile) -> str:
    digest = hmac.new(settings.SECRET_KEY.encode(), f"{org.pk}:{profile.pk}".encode(), hashlib.sha256)
    return "مرشح #" + digest.hexdigest()[:4].upper()


def profile_from_token(org: Organization, token: str) -> ProgrammerProfile:
    try:
        data = signing.loads(token, salt=TOKEN_SALT)
    except signing.BadSignature:
        data = None
    if not data or data.get("o") != str(org.pk):
        raise ApiError(404, "not_found", "المرشح غير موجود.")
    profile = ProgrammerProfile.objects.select_related("user").filter(pk=data["p"]).first()
    if profile is None or not profile.user.is_active:
        raise ApiError(404, "not_found", "المرشح غير موجود.")
    return profile


def candidate_score(profile: ProgrammerProfile, techs: list) -> tuple[float, dict]:
    """Design 8.6. Missing history gets neutral defaults rather than zero."""
    done = Assignment.objects.filter(programmer=profile, status=AssignmentStatus.COMPLETED)
    completed = done.count()
    left = Assignment.objects.filter(
        programmer=profile,
        leave_reason__in=[LeaveReason.WITHDREW, LeaveReason.INACTIVE, LeaveReason.REMOVED],
    ).count()
    avg = Certificate.objects.filter(
        programmer=profile, revoked_at__isnull=True, reviewer_rating__isnull=False
    ).aggregate(a=Avg("reviewer_rating"))["a"]
    tech = skill_match(profile, techs) if techs else 0.5
    quality = avg / 5 if avg is not None else 0.6
    reliability = completed / (completed + left) if completed + left else 0.7
    team = min(done.filter(project__mode=Mode.TEAM).count() / 2, 1.0)
    level = LEVEL_NORM[profile.level]
    score = 0.35 * tech + 0.25 * quality + 0.20 * reliability + 0.10 * team + 0.10 * level
    breakdown = {
        "tech_match": round(tech, 3),
        "quality": round(quality, 3),
        "reliability": round(reliability, 3),
        "team_experience": round(team, 3),
        "level": level,
    }
    stats = {
        "projects_completed": completed,
        "avg_rating": round(avg, 2) if avg is not None else None,
    }
    return round(score, 4), {"breakdown": breakdown, **stats}


def candidate_card(org: Organization, profile: ProgrammerProfile, techs: list) -> dict:
    score, info = candidate_score(profile, techs)
    verified = (
        ProgrammerSkill.objects.filter(programmer=profile)
        .exclude(source=SkillSource.SELF)
        .values_list("technology__name", flat=True)
        .distinct()
    )
    return {
        "token": token_for(org, profile),
        "label": label_for(org, profile),
        "level": profile.level,
        "score": score,
        "breakdown": info["breakdown"],
        "projects_completed": info["projects_completed"],
        "avg_rating": info["avg_rating"],
        "technologies": sorted(set(verified)),
    }


def log_views(org: Organization, viewer, profiles: list, context: str) -> None:
    CandidateView.objects.bulk_create(
        [CandidateView(organization=org, programmer=p, viewer=viewer, context=context) for p in profiles]
    )


def requesting_orgs(track: Track) -> set:
    return set(
        track.skill_requests.filter(
            status__in=[SkillRequestStatus.MERGED, SkillRequestStatus.FULFILLED]
        ).values_list("organization_id", flat=True)
    )


def track_candidates(org: Organization, track: Track, viewer) -> list[dict]:
    if org.pk not in requesting_orgs(track):
        raise ApiError(404, "not_found", "المسار غير موجود.")
    techs = list(track.technologies.all())
    enrollments = list(
        track.enrollments.filter(status__in=[EnrollmentStatus.ENROLLED, EnrollmentStatus.COMPLETED])
        .select_related("programmer")
        .filter(programmer__user__is_active=True)
    )
    from apps.tracks.services import progress_of

    out = []
    for e in enrollments:
        card = candidate_card(org, e.programmer, techs)
        done, total = progress_of(e)
        out.append({**card, "track_status": e.status, "track_done": done, "track_total": total})
    log_views(org, viewer, [e.programmer for e in enrollments], ViewContext.TRACK)
    # Graduates first, then by score.
    out.sort(key=lambda c: (c["track_status"] != EnrollmentStatus.COMPLETED, -c["score"]))
    return out


def reserved_for_others(org: Organization):
    """Graduates still inside another company's first-look window are hidden from search."""
    now = timezone.now()
    reserved = TrackEnrollment.objects.filter(
        status=EnrollmentStatus.COMPLETED, track__first_look_until__gt=now
    ).exclude(track__skill_requests__organization=org)
    return reserved.values("programmer_id")


def search(org: Organization, viewer, *, tech_slugs: list, level: str | None) -> list[dict]:
    from apps.catalog.models import Technology

    techs = list(Technology.objects.filter(slug__in=tech_slugs)) if tech_slugs else []
    qs = (
        ProgrammerProfile.objects.filter(
            is_public=True,
            user__is_active=True,
            status__in=[ProgrammerStatus.ACTIVE, ProgrammerStatus.ALUMNI],
        )
        .filter(
            Q(assignments__status=AssignmentStatus.COMPLETED)
            | Q(track_enrollments__status=EnrollmentStatus.COMPLETED)
        )
        .exclude(pk__in=reserved_for_others(org))
        .distinct()
    )
    if level:
        qs = qs.filter(level=level)
    if techs:
        qs = qs.filter(skills__technology__in=techs).distinct()
    profiles = list(qs[:200])
    cards = sorted((candidate_card(org, p, techs) for p in profiles), key=lambda c: -c["score"])[
        :SEARCH_LIMIT
    ]
    shown = {c["token"] for c in cards}
    log_views(org, viewer, [p for p in profiles if token_for(org, p) in shown], ViewContext.SEARCH)
    return cards


# ---------- engagement requests ----------


@transaction.atomic
def send_engagement(
    member: OrganizationMember, token: str, *, kind: str, message: str, track_id=None, request=None
) -> EngagementRequest:
    org = member.organization
    if not org.verified:
        raise ApiError(
            403, "org_not_verified", "لازم المنظمة تكون موثّقة من الإدارة قبل التواصل ويا المبرمجين."
        )
    ratelimit.hit(f"engage:{org.pk}", limit=20, window_seconds=24 * 3600)
    profile = profile_from_token(org, token)
    if EngagementRequest.objects.filter(
        organization=org, programmer=profile, status=EngagementStatus.SENT
    ).exists():
        raise ApiError(409, "already_sent", "عندكم طلب مفتوح لهالمرشح.")
    track = None
    if track_id:
        track = Track.objects.filter(pk=track_id).first()
        if track is None or org.pk not in requesting_orgs(track):
            track = None
    e = EngagementRequest.objects.create(
        organization=org,
        programmer=profile,
        sent_by=member.user,
        kind=kind,
        track=track,
        message=message,
        expires_at=timezone.now() + timedelta(days=ENGAGEMENT_DAYS),
    )
    audit("engagement.send", actor=member.user, target=e, data={"kind": kind}, request=request)
    notify(
        [profile.user],
        "engagement_received",
        f"«{org.name}» تريد تتواصل وياك",
        f"نوع الطلب: {e.get_kind_display()}. عندك {ENGAGEMENT_DAYS} أيام ترد. بياناتك ما تنكشف إلا إذا قبلت.",
        "/me/requests",
    )
    return e


@transaction.atomic
def respond(e: EngagementRequest, profile: ProgrammerProfile, *, accept: bool, note: str, request=None):
    e = EngagementRequest.objects.select_for_update().get(pk=e.pk)
    if e.programmer_id != profile.pk:
        raise ApiError(404, "not_found", "الطلب غير موجود.")
    if e.status == EngagementStatus.SENT and e.expires_at <= timezone.now():
        raise ApiError(409, "expired", "انتهت مدة هالطلب.")
    e.responded_at, e.response_note = timezone.now(), note
    e.save(update_fields=["responded_at", "response_note", "updated_at"])
    e.transition(EngagementStatus.ACCEPTED if accept else EngagementStatus.DECLINED, actor=profile.user)
    audit("engagement.respond", actor=profile.user, target=e, data={"accept": accept}, request=request)
    if accept:
        CandidateView.objects.create(
            organization=e.organization,
            programmer=profile,
            viewer=None,
            context=ViewContext.DIRECT,
            anonymized=False,
        )
    who = profile.user.full_name if accept else label_for(e.organization, profile)
    notify(
        org_users(e.organization),
        "engagement_answered",
        f"{who} {'قبل' if accept else 'اعتذر عن'} طلبكم",
        "بيانات التواصل صارت ظاهرة بصفحة المواهب." if accept else note,
        "/org/talent",
    )
    return e


def withdraw(e: EngagementRequest, user, request=None) -> EngagementRequest:
    e.transition(EngagementStatus.WITHDRAWN, actor=user)
    audit("engagement.withdraw", actor=user, target=e, request=request)
    return e


def expire_due() -> int:
    n = 0
    for e in EngagementRequest.objects.filter(status=EngagementStatus.SENT, expires_at__lte=timezone.now()):
        e.transition(EngagementStatus.EXPIRED, reason="7 days without an answer")
        n += 1
    return n


# ---------- hires ----------


def hires_last_12_months(org: Organization, exclude=None) -> int:
    since = timezone.localdate() - timedelta(days=365)
    qs = Hire.objects.filter(organization=org, status__in=COUNTED_HIRES, start_date__gte=since)
    if exclude is not None:
        qs = qs.exclude(pk=exclude.pk)
    return qs.count()


def from_own_track(hire: Hire) -> bool:
    return bool(hire.track_id) and hire.organization_id in requesting_orgs(hire.track)


def hiring_fee(hire: Hire, currency: str) -> dict:
    """Design 8.7, in integer minor units."""
    cfg = PricingConfig.current(currency)
    if cfg is None or not cfg.hiring_fee_base:
        raise ApiError(409, "hiring_fee_unset", "رسم التوظيف لهالعملة ما انضبط بعد؛ تواصلوا ويا الإدارة.")
    base = cfg.hiring_fee_base * LEVEL_MULTIPLIER[hire.level_at_hire] // 100
    n = hires_last_12_months(hire.organization, exclude=hire) + 1
    disc = 0 if n == 1 else 15 if n == 2 else 25 if n <= 5 else 35
    own = from_own_track(hire)
    if own:
        disc += 10
    disc = min(disc, 40)
    return {
        "currency": currency,
        "base": base,
        "discount": disc,
        "fee": base * (100 - disc) // 100,
        "hire_number": n,
        "own_track": own,
        "level": hire.level_at_hire,
    }


@transaction.atomic
def report_hire(
    e: EngagementRequest, user, *, start_date, role_title: str, currency: str, request=None
) -> Hire:
    e = (
        EngagementRequest.objects.select_for_update()
        .select_related("organization", "programmer__user")
        .get(pk=e.pk)
    )
    by_programmer = e.programmer.user_id == user.pk
    if not by_programmer:
        membership(user, e.organization_id)
    if e.status != EngagementStatus.ACCEPTED:
        raise ApiError(409, "engagement_not_accepted", "التوظيف يتسجل على طلب مقبول بس.")
    if Hire.objects.filter(engagement=e).exists():
        raise ApiError(409, "already_reported", "هالتوظيف متسجل.")
    source = (
        HireSource.SELF_REPORTED
        if by_programmer
        else HireSource.TRACK
        if e.track_id
        else HireSource.PROJECT
        if e.project_id
        else HireSource.DIRECT
    )
    hire = Hire.objects.create(
        organization=e.organization,
        programmer=e.programmer,
        reported_by=user,
        source=source,
        track=e.track,
        engagement=e,
        role_title=role_title,
        level_at_hire=e.programmer.level,
        start_date=start_date,
        currency=currency,
    )
    audit("hire.report", actor=user, target=hire, data={"source": source}, request=request)
    if by_programmer:
        notify(
            org_users(e.organization),
            "hire_reported",
            f"{e.programmer.user.full_name} بلّغ إنه انضم لكم",
            "أكدوا التوظيف أو اعترضوا عليه من صفحة المواهب.",
            "/org/talent",
        )
    else:
        confirm(hire, user, request=request)
    return hire


@transaction.atomic
def confirm(hire: Hire, user, request=None) -> Hire:
    hire = Hire.objects.select_for_update().select_related("organization", "programmer__user").get(pk=hire.pk)
    fee = hiring_fee(hire, hire.currency)
    hire.transition(HireStatus.CONFIRMED, actor=user)
    hire.base_fee, hire.discount_percent, hire.fee_amount = fee["base"], fee["discount"], fee["fee"]
    hire.fee_breakdown = fee
    hire.fee_due_at = hire.start_date + timedelta(days=FEE_DUE_DAYS)
    hire.guarantee_ends_at = hire.start_date + timedelta(days=GUARANTEE_DAYS)
    hire.save()
    hire.transition(HireStatus.FEE_DUE, actor=user)
    audit("hire.confirm", actor=user, target=hire, data=fee, request=request)
    notify(
        [hire.programmer.user],
        "hire_confirmed",
        f"مبروك! توظيفك بـ«{hire.organization.name}» تأكد",
        hire.role_title,
        "/me/requests",
    )
    notify(
        admins(),
        "hire_confirmed",
        f"توظيف جديد: {hire.organization.name}",
        "رسم مستحق للتحصيل.",
        "/admin/talent",
    )
    _maybe_fulfil(hire)
    return hire


def _maybe_fulfil(hire: Hire) -> None:
    if not hire.track_id:
        return
    for req in hire.track.skill_requests.filter(
        organization=hire.organization, status=SkillRequestStatus.MERGED
    ):
        hired = Hire.objects.filter(
            organization=hire.organization, track=hire.track, status__in=COUNTED_HIRES
        ).count()
        if hired >= req.expected_hires:
            req.transition(SkillRequestStatus.FULFILLED, reason=f"{hired} hires")


def dispute(hire: Hire, user, note: str, request=None) -> Hire:
    hire.admin_note = note
    hire.save(update_fields=["admin_note", "updated_at"])
    hire.transition(HireStatus.DISPUTED, actor=user)
    audit("hire.dispute", actor=user, target=hire, request=request)
    notify(admins(), "hire_disputed", f"اعتراض على توظيف: {hire.organization.name}", note, "/admin/talent")
    return hire


def request_replacement(hire: Hire, user, reason: str, request=None) -> Hire:
    if hire.guarantee_ends_at is None or timezone.localdate() > hire.guarantee_ends_at:
        raise ApiError(409, "guarantee_over", "انتهت فترة الضمان (60 يوم من بداية الدوام).")
    hire.replacement_reason = reason
    hire.save(update_fields=["replacement_reason", "updated_at"])
    hire.transition(HireStatus.REPLACEMENT_REQUESTED, actor=user)
    audit("hire.replacement", actor=user, target=hire, request=request)
    notify(admins(), "hire_replacement", f"طلب بديل: {hire.organization.name}", reason, "/admin/talent")
    return hire


@transaction.atomic
def admin_set(hire: Hire, to: str, actor, note: str, request=None) -> Hire:
    if to == HireStatus.CONFIRMED:
        hire.admin_note = note
        hire.save(update_fields=["admin_note", "updated_at"])
        return confirm(hire, actor, request=request)
    hire.admin_note = note
    hire.save(update_fields=["admin_note", "updated_at"])
    if to == HireStatus.FEE_PAID:
        from apps.payments.services import record_hiring_fee

        record_hiring_fee(hire, actor, note)
    hire.transition(to, actor=actor, reason=note)
    audit("hire.admin_status", actor=actor, target=hire, data={"to": to}, request=request)
    return hire


REMIND_EVERY = timedelta(days=7)


def remind_overdue_fees() -> int:
    """Daily: a hiring fee past its due date reminds the organization and the admins, at most once a week."""
    now = timezone.now()
    overdue = Hire.objects.filter(status=HireStatus.FEE_DUE, fee_due_at__lt=now.date()).filter(
        Q(fee_reminded_at__isnull=True) | Q(fee_reminded_at__lt=now - REMIND_EVERY)
    )
    sent = 0
    for hire in overdue.select_related("organization"):
        days = (now.date() - hire.fee_due_at).days
        notify(
            org_users(hire.organization),
            "hire_fee_overdue",
            "رسم توظيف متأخر",
            f"رسم توظيف «{hire.role_title}» ({hire.fee_amount} {hire.currency}) متأخر {days} يوم. "
            "حولوه وراسلونا بالوصل حتى تبقى ضمانة الاستبدال سارية.",
            "/org/talent",
        )
        notify(
            admins(),
            "hire_fee_overdue",
            f"رسم متأخر: {hire.organization.name}",
            f"{hire.fee_amount} {hire.currency}، متأخر {days} يوم.",
            "/admin/talent",
        )
        Hire.objects.filter(pk=hire.pk).update(fee_reminded_at=now)
        sent += 1
    return sent
