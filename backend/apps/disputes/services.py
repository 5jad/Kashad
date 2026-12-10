"""Disputes (report §9.6): any party opens one, the supervisor (or an admin) rules, and the ruling binds."""

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.core.audit import audit
from apps.core.errors import ApiError
from apps.execution.services import role_in
from apps.notifications import events as ev
from apps.notifications.services import notify
from apps.projects.models import Project, ProjectStatus

from .models import Against, Dispute, DisputeMessage, DisputeStatus, Outcome, ReasonKind

OPENABLE = {"in_progress", "at_risk", "final_review", "delivered", "warranty"}
OUTCOMES_BY_STAGE = {
    "in_progress": [Outcome.CONTINUE_WORK, Outcome.CANCEL_PROJECT],
    "at_risk": [Outcome.CONTINUE_WORK, Outcome.CANCEL_PROJECT],
    "final_review": [Outcome.CONTINUE_WORK, Outcome.CANCEL_PROJECT],
    "delivered": [Outcome.ACCEPT_DELIVERY, Outcome.CONTINUE_WORK, Outcome.CANCEL_PROJECT],
    "warranty": [Outcome.BACK_TO_WARRANTY, Outcome.CONTINUE_WORK],
}
TARGET = {
    Outcome.CONTINUE_WORK: ProjectStatus.IN_PROGRESS,
    Outcome.ACCEPT_DELIVERY: ProjectStatus.DELIVERED,
    Outcome.BACK_TO_WARRANTY: ProjectStatus.WARRANTY,
    Outcome.CANCEL_PROJECT: ProjectStatus.CANCELLED,
}


def parties(d: Dispute) -> list:
    """Everyone who hears about the dispute (admins are added where they judge)."""
    p = d.project
    people = [d.opened_by, *ev.team_users(p), *ev.client_users(p), ev.reviewer_user(p)]
    if d.arbiter is None:
        people += ev.admins()
    return people


def is_arbiter(user, d: Dispute) -> bool:
    return bool(user.is_staff or (d.arbiter_id and d.arbiter_id == user.pk))


def can_see(user, d: Dispute) -> bool:
    return is_arbiter(user, d) or role_in(user, d.project) is not None


def allowed_outcomes(d: Dispute) -> list[str]:
    return [str(o) for o in OUTCOMES_BY_STAGE.get(d.project_status_before, [])]


@transaction.atomic
def open_dispute(project: Project, user, *, reason_kind: str, description: str, request=None) -> Dispute:
    project = (
        Project.objects.select_for_update(of=("self",))
        .select_related("reviewer_link__reviewer")
        .get(pk=project.pk)
    )
    role = role_in(user, project)
    if role not in {"programmer", "client", "reviewer"}:
        raise ApiError(403, "forbidden", "بس أطراف المشروع يكدرون يفتحون نزاع.")
    if project.status not in OPENABLE:
        raise ApiError(409, "not_disputable", "ما ينفتح نزاع على المشروع بحالته الحالية.")
    reviewer = ev.reviewer_user(project)
    # A dispute about the supervisor, or opened by them, goes to the admins (report §9.6).
    about_reviewer = reason_kind == ReasonKind.REVIEWER_CONFLICT or (reviewer and reviewer.pk == user.pk)
    try:
        with transaction.atomic():
            d = Dispute.objects.create(
                project=project,
                opened_by=user,
                reason_kind=reason_kind,
                description=description.strip(),
                arbiter=None if about_reviewer else reviewer,
                project_status_before=project.status,
            )
    except IntegrityError:
        raise ApiError(409, "dispute_exists", "اكو نزاع مفتوح على هالمشروع.") from None
    project.transition(ProjectStatus.DISPUTED, actor=user, reason=f"dispute: {reason_kind}")
    audit("dispute.open", actor=user, target=d, data={"reason": reason_kind}, request=request)
    notify(
        [u for u in parties(d) if u and u.pk != user.pk],
        "dispute_opened",
        f"انفتح نزاع على «{project.title}»",
        f"السبب: {ReasonKind(reason_kind).label}. الشغل متوقف لحد الحكم.",
        f"/disputes/{d.pk}",
        project=str(project.pk),
    )
    return d


@transaction.atomic
def post_message(d: Dispute, user, body: str) -> DisputeMessage:
    if d.status == DisputeStatus.RESOLVED:
        raise ApiError(409, "resolved", "النزاع انحسم.")
    m = DisputeMessage.objects.create(dispute=d, author=user, body=body.strip())
    if is_arbiter(user, d) and d.status == DisputeStatus.OPEN:
        d.status = DisputeStatus.UNDER_REVIEW
        d.save(update_fields=["status", "updated_at"])
    notify(
        [u for u in parties(d) if u and u.pk != user.pk],
        "dispute_message",
        f"رد جديد بنزاع «{d.project.title}»",
        body.strip()[:200],
        f"/disputes/{d.pk}",
        project=str(d.project_id),
    )
    return m


@transaction.atomic
def decide(d: Dispute, user, *, outcome: str, against: str, decision: str, request=None) -> Dispute:
    d = Dispute.objects.select_for_update().select_related("project").get(pk=d.pk)
    if not is_arbiter(user, d):
        raise ApiError(403, "not_arbiter", "الحكم للمشرف المعيّن أو الإدارة.")
    if d.status == DisputeStatus.RESOLVED:
        raise ApiError(409, "resolved", "النزاع انحسم.")
    if outcome not in allowed_outcomes(d):
        raise ApiError(
            422, "bad_outcome", "هذا الحكم ما يناسب مرحلة المشروع.", {"allowed": allowed_outcomes(d)}
        )
    if against == Against.REVIEWER and d.arbiter_id == user.pk and not user.is_staff:
        raise ApiError(403, "self_judgement", "ما تكدر تحكم على نفسك.")
    if len(decision.strip()) < 20:
        raise ApiError(422, "decision_required", "اكتب الحكم وسببه بوضوح.")

    now = timezone.now()
    d.status, d.outcome, d.against, d.decision = DisputeStatus.RESOLVED, outcome, against, decision.strip()
    d.decided_by, d.decided_at = user, now
    d.save()

    project = Project.objects.select_for_update().get(pk=d.project_id)
    if outcome == Outcome.BACK_TO_WARRANTY and project.warranty_ends_at:
        # The warranty clock stood still while the dispute was open.
        project.warranty_ends_at += now - d.created_at
        project.save(update_fields=["warranty_ends_at", "updated_at"])
    project.transition(TARGET[Outcome(outcome)], actor=user, reason=f"dispute ruling: {outcome}")
    if outcome == Outcome.ACCEPT_DELIVERY:
        from apps.progress.services import _start_warranty

        _start_warranty(project, user, "dispute ruling: delivery accepted")

    audit(
        "dispute.decide", actor=user, target=d, data={"outcome": outcome, "against": against}, request=request
    )
    notify(
        [u for u in parties(d) if u and u.pk != user.pk],
        "dispute_resolved",
        f"انحسم النزاع على «{project.title}»: {Outcome(outcome).label}",
        d.decision[:300],
        f"/disputes/{d.pk}",
        project=str(project.pk),
    )
    reviewer = ev.reviewer_user(project)
    if reviewer is not None:
        from apps.quality.services import recompute

        recompute(reviewer)
    return d


def disputes_lost_by(profile) -> int:
    """Resolved disputes that went against a team this programmer was on."""
    return (
        Dispute.objects.filter(
            status=DisputeStatus.RESOLVED,
            against=Against.PROGRAMMERS,
            project__assignments__programmer=profile,
        )
        .distinct()
        .count()
    )
