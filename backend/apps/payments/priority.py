"""Priority (design 5.4, 8.2): a client pays a fee so the best-matched 30% see the project first for 48 hours.

The fee is fixed on the project when the client asks for it and taken from escrow only when the window opens.
Windows are capped platform-wide: at most 30% of open projects run one at a time, the rest wait in a queue
that an hourly task drains.
"""

import math
from datetime import timedelta

from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from apps.core.audit import audit
from apps.core.errors import ApiError
from apps.notifications.events import client_users
from apps.notifications.services import notify
from apps.projects.models import Category, PricingConfig, Project, ProjectStatus

from . import ledger
from .ledger import Leg
from .models import TxKind

WINDOW = timedelta(hours=48)
PLATFORM_CAP = 0.30
TOP_SHARE = 0.30
# A client may switch priority on or off until the project opens.
CHANGEABLE = {
    ProjectStatus.DRAFT,
    ProjectStatus.CHANGES_REQUESTED,
    ProjectStatus.PENDING_REVIEW,
    ProjectStatus.AWAITING_DEPOSIT,
}
OPEN_STATUSES = {ProjectStatus.OPEN, ProjectStatus.SELECTING}


def required_deposit(project: Project) -> int:
    fee = project.priority_fee_amount or 0 if project.priority_requested else 0
    return (project.price_amount or 0) + fee


def in_window(project: Project, at=None) -> bool:
    ends = project.priority_window_ends_at
    return bool(ends and ends > (at or timezone.now()))


@transaction.atomic
def set_priority(project: Project, actor, *, enabled: bool, request=None) -> Project:
    project = Project.objects.select_for_update().get(pk=project.pk)
    if project.category != Category.PAID or not project.currency:
        raise ApiError(409, "not_paid", "الأولوية للمشاريع المدفوعة بس.")
    if project.status not in CHANGEABLE or project.priority_fee_paid or project.priority_queued_at:
        raise ApiError(409, "priority_locked", "ما تكدر تغير الأولوية بعد ما المشروع انفتح أو دخل الطابور.")
    if enabled:
        config = PricingConfig.current(project.currency)
        if not config or not config.priority_fee:
            raise ApiError(409, "priority_unpriced", "رسم الأولوية مو محدد لهالعملة بعد.")
        project.priority_requested, project.priority_fee_amount = True, config.priority_fee
    else:
        project.priority_requested, project.priority_fee_amount = False, None
    project.save(update_fields=["priority_requested", "priority_fee_amount", "updated_at"])
    audit(
        "project.priority",
        actor=actor,
        target=project,
        data={"enabled": enabled, "fee": project.priority_fee_amount},
        request=request,
    )
    return project


def _room_for_window(now) -> bool:
    """A new window fits if none runs, or if running windows stay within 30% of open projects with it."""
    open_projects = Project.objects.filter(status__in=OPEN_STATUSES)
    running = open_projects.filter(priority_window_ends_at__gt=now).count()
    if running == 0:
        return True
    return running + 1 <= PLATFORM_CAP * (open_projects.count() + 1)


def open_funded(project: Project, actor, *, reason: str) -> str:
    """Called with the project locked once escrow covers what is required. Returns a line for the client."""
    now = timezone.now()
    if not project.priority_requested:
        _publish(project, actor, reason)
        return "المبلغ كامل محجوز، والمشروع انتشر للمبرمجين."
    if not _room_for_window(now):
        if not project.priority_queued_at:
            project.priority_queued_at = now
            project.save(update_fields=["priority_queued_at", "updated_at"])
        return "المبلغ كامل محجوز. مشاريع الأولوية وصلت حدها هسه، فمشروعكم بالطابور وينفتح أول ما يصير مكان."
    _start_window(project, actor, now)
    _publish(project, actor, reason)
    return "المبلغ كامل محجوز، والمشروع انفتح بأولوية 48 ساعة للأنسب."


def _start_window(project: Project, actor, now) -> None:
    fee = project.priority_fee_amount or 0
    if fee:
        from .services import escrow

        ledger.post(
            TxKind.PRIORITY_FEE,
            project.currency,
            [Leg(escrow(project), -fee, "رسم الأولوية"), Leg(ledger.platform(project.currency), fee)],
            key=f"priority:{project.pk}",
            project=project,
            memo="رسم الأولوية",
            actor=actor,
        )
    project.priority_fee_paid = True
    project.priority_queued_at = None
    project.priority_window_ends_at = now + WINDOW
    project.save(
        update_fields=["priority_fee_paid", "priority_queued_at", "priority_window_ends_at", "updated_at"]
    )


def _publish(project: Project, actor, reason: str) -> None:
    project.published_at = timezone.now()
    project.save(update_fields=["published_at", "updated_at"])
    project.transition(ProjectStatus.OPEN, actor=actor, reason=reason)


def promote_queue() -> int:
    """Hourly: open queued priority projects while there is room, oldest first."""
    opened = 0
    queued = Project.objects.filter(
        status=ProjectStatus.AWAITING_DEPOSIT, priority_queued_at__isnull=False
    ).order_by("priority_queued_at")
    for pk in list(queued.values_list("pk", flat=True)):
        with transaction.atomic():
            project = Project.objects.select_for_update().get(pk=pk)
            if project.status != ProjectStatus.AWAITING_DEPOSIT or not project.priority_queued_at:
                continue
            now = timezone.now()
            if not _room_for_window(now):
                break
            from .services import escrow

            if ledger.balance(escrow(project)) < required_deposit(project):
                continue  # partly refunded while waiting: it needs a new deposit, not a window
            _start_window(project, None, now)
            _publish(project, None, "priority queue")
            notify(
                client_users(project),
                "priority_opened",
                f"انفتح مشروعكم «{project.title}» بالأولوية",
                "صار مكان بمشاريع الأولوية، والمشروع هسه ظاهر للأنسب لمدة 48 ساعة.",
                "/client/projects",
            )
            opened += 1
    return opened


def leave_queue(project: Project) -> None:
    if project.priority_queued_at:
        project.priority_queued_at = None
        project.save(update_fields=["priority_queued_at", "updated_at"])


# ---------- who may apply during a window ----------


def top_threshold(seat) -> float:
    """The lowest rank score that is still inside the top 30% of active programmers for this seat."""
    key = f"priority:top:{seat.pk}"
    cached = cache.get(key)
    if cached is not None:
        return cached
    from apps.profiles.models import ProgrammerProfile, ProgrammerStatus
    from apps.projects.services import rank

    pool = ProgrammerProfile.objects.filter(status=ProgrammerStatus.ACTIVE, level=seat.required_level)
    scores = sorted((rank(p, seat)[0] for p in pool), reverse=True)
    threshold = scores[max(math.ceil(len(scores) * TOP_SHARE), 1) - 1] if scores else 0.0
    cache.set(key, threshold, 600)
    return threshold


def in_top_share(profile, seat) -> bool:
    from apps.projects.services import rank

    return rank(profile, seat)[0] >= top_threshold(seat)


def last_was_priority(profile) -> bool:
    last = profile.assignments.select_related("project").order_by("-created_at").first()
    return bool(last and last.project.priority_fee_paid)
