"""Deposits, milestone releases, the quality pool, refunds, payouts and hiring fees (design 4.2–4.4, 8.8)."""

import base64
import hashlib
import math
from collections import defaultdict
from fractions import Fraction

from cryptography.fernet import Fernet
from django.conf import settings
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from uuid6 import uuid7

from apps.core.audit import audit
from apps.core.errors import ApiError
from apps.core.money import PLATFORM_PERCENT, REVIEWER_PERCENT
from apps.execution.models import Milestone, MilestoneStatus, Review, ReviewTarget, Task, TaskStatus
from apps.notifications.events import admins, client_users
from apps.notifications.services import notify
from apps.projects.models import Assignment, Category, Project, ProjectStatus

from . import ledger, priority
from .ledger import Leg
from .models import (
    AccountKind,
    Deposit,
    DepositStatus,
    LedgerAccount,
    Payout,
    PayoutStatus,
    ReleaseShare,
    TxKind,
)

POOL_THRESHOLD = 0.9
REFUNDABLE = {
    ProjectStatus.AWAITING_DEPOSIT,
    ProjectStatus.OPEN,
    ProjectStatus.SELECTING,
    ProjectStatus.CANCELLED,
}


def escrow(project: Project) -> LedgerAccount:
    return ledger.account(AccountKind.CLIENT_ESCROW, project.currency, project=project)


def pool(project: Project) -> LedgerAccount:
    return ledger.account(AccountKind.QUALITY_POOL, project.currency, project=project)


def wallet(user, currency: str, *, reviewer: bool = False) -> LedgerAccount:
    kind = AccountKind.REVIEWER_WALLET if reviewer else AccountKind.PROGRAMMER_WALLET
    return ledger.account(kind, currency, user=user)


def _require_paid(project: Project) -> None:
    if project.category != Category.PAID or not project.currency:
        raise ApiError(409, "not_paid_project", "هالمشروع مو مدفوع.")


# ---------- deposits ----------


def submit_deposit(
    project: Project, user, *, amount: int, method: str, reference: str, note: str, request=None
):
    _require_paid(project)
    if project.status != ProjectStatus.AWAITING_DEPOSIT:
        raise ApiError(409, "not_awaiting_deposit", "المشروع مو بانتظار إيداع.")
    if project.deposits.filter(status=DepositStatus.PENDING).exists():
        raise ApiError(409, "deposit_pending", "عندكم إيداع بانتظار تأكيد الإدارة.")
    d = Deposit.objects.create(
        project=project,
        submitted_by=user,
        currency=project.currency,
        declared_amount=amount,
        method=method,
        reference=reference,
        note=note,
    )
    audit("deposit.submit", actor=user, target=d, data={"amount": amount}, request=request)
    notify(
        admins(), "deposit_submitted", f"إيداع بانتظار التأكيد: {project.title}", reference, "/admin/payments"
    )
    return d


@transaction.atomic
def confirm_deposit(d: Deposit, actor, *, amount: int, note: str, request=None) -> Deposit:
    d = Deposit.objects.select_for_update().select_related("project").get(pk=d.pk)
    if d.status != DepositStatus.PENDING:
        raise ApiError(409, "invalid_transition", "هالإيداع مو بانتظار التأكيد.")
    project = d.project
    d.confirmed_amount, d.decided_by, d.decided_at, d.admin_note = amount, actor, timezone.now(), note
    d.save(update_fields=["confirmed_amount", "decided_by", "decided_at", "admin_note", "updated_at"])
    d.transition(DepositStatus.CONFIRMED, actor=actor)
    ledger.post(
        TxKind.DEPOSIT,
        d.currency,
        [Leg(ledger.external(d.currency), -amount), Leg(escrow(project), amount, "إيداع العميل")],
        key=f"deposit:{d.pk}",
        reference=d,
        project=project,
        memo=d.reference,
        actor=actor,
    )
    audit("deposit.confirm", actor=actor, target=d, data={"amount": amount}, request=request)
    held = ledger.balance(escrow(project))
    needed = priority.required_deposit(project)
    if project.status == ProjectStatus.AWAITING_DEPOSIT and held >= needed:
        project = Project.objects.select_for_update().get(pk=project.pk)
        body = priority.open_funded(project, actor, reason="deposit covers the price")
    else:
        body = f"المحجوز لحد هسه {held} من {needed}. يبقى الفرق."
    notify(
        client_users(project),
        "deposit_confirmed",
        f"تأكد إيداعكم لمشروع «{project.title}»",
        body,
        "/client/projects",
    )
    return d


def reject_deposit(d: Deposit, actor, note: str, request=None) -> Deposit:
    d.decided_by, d.decided_at, d.admin_note = actor, timezone.now(), note
    d.save(update_fields=["decided_by", "decided_at", "admin_note", "updated_at"])
    d.transition(DepositStatus.REJECTED, actor=actor, reason=note)
    audit("deposit.reject", actor=actor, target=d, request=request)
    notify(
        client_users(d.project),
        "deposit_rejected",
        f"ما تأكد الإيداع لمشروع «{d.project.title}»",
        note,
        "/client/projects",
    )
    return d


# ---------- splitting (design 8.8) ----------


def _task_parts(tasks) -> dict:
    """programmer_id -> exact weight of done tasks; a task with several assignees is split evenly."""
    weights: dict = defaultdict(Fraction)
    for task in tasks:
        people = list(task.assignees.all())
        for p in people:
            weights[p.pk] += Fraction(task.weight, len(people))
    return weights


def _factor(milestone: Milestone | None, project: Project, programmer) -> Fraction:
    """Quality factor = average reviewer rating of this programmer's approved tasks / 5 (design 4.3)."""
    reviews = Review.objects.filter(
        project=project,
        target_kind=ReviewTarget.TASK,
        decision=Review.Decision.APPROVED,
        rating__isnull=False,
        task__assignees=programmer,
    )
    if milestone is not None:
        reviews = reviews.filter(task__milestone=milestone)
    ratings = list(reviews.values_list("rating", flat=True))
    if not ratings:
        return Fraction(1)
    return Fraction(sum(ratings), 5 * len(ratings))


def split(project: Project, amount: int, milestone: Milestone | None) -> dict:
    """Integer split. Rounding leftovers and quality deductions go to the pool, never to the platform."""
    reviewer = amount * REVIEWER_PERCENT // 100
    platform = amount * PLATFORM_PERCENT // 100
    team = amount - reviewer - platform
    tasks = Task.objects.filter(project=project, status=TaskStatus.DONE).prefetch_related("assignees")
    if milestone is not None:
        tasks = tasks.filter(milestone=milestone)
    weights = _task_parts(tasks)
    shares = []
    for seat in project.seats.all():
        seat_amount = team * seat.weight_percent // 100
        if seat_amount == 0:
            continue
        holders = list(
            Assignment.objects.filter(seat=seat).select_related("programmer__user").order_by("joined_at")
        )
        if not holders:
            continue
        w = {a.pk: weights.get(a.programmer_id, Fraction(0)) for a in holders}
        total = sum(w.values(), Fraction(0))
        if total == 0:  # no task attributed: the seat's current holder gets it
            current = next((a for a in holders if a.status == "active"), holders[-1])
            w, total = {current.pk: Fraction(1)}, Fraction(1)
        for a in holders:
            if not w.get(a.pk):
                continue
            base = math.floor(seat_amount * w[a.pk] / total)
            factor = _factor(milestone, project, a.programmer)
            shares.append(
                {"assignment": a, "base": base, "factor": float(factor), "amount": math.floor(base * factor)}
            )
    paid = sum(s["amount"] for s in shares)
    return {
        "amount": amount,
        "team": team,
        "reviewer": reviewer,
        "platform": platform,
        "shares": shares,
        "pool": team - paid,
    }


def _post_release(project: Project, kind: str, amount: int, key: str, milestone, actor) -> None:
    currency = project.currency
    parts = split(project, amount, milestone)
    link = getattr(project, "reviewer_link", None)
    legs = [Leg(escrow(project), -amount, "تحرير")]
    for s in parts["shares"]:
        legs.append(
            Leg(wallet(s["assignment"].programmer.user, currency), s["amount"], f"حصة × {s['factor']}")
        )
    if link is not None:
        legs.append(Leg(wallet(link.reviewer, currency, reviewer=True), parts["reviewer"], "المراجعة 10%"))
        pool_amount = parts["pool"]
    else:  # no reviewer on record: that share stays with the programmers' pool
        pool_amount = parts["pool"] + parts["reviewer"]
    legs.append(Leg(pool(project), pool_amount, "صندوق الجودة"))
    legs.append(Leg(ledger.platform(currency), parts["platform"], "المنصة 20%"))
    tx = ledger.post(
        kind,
        currency,
        legs,
        key=key,
        reference=milestone or project,
        project=project,
        data={k: v for k, v in parts.items() if k != "shares"},
        actor=actor,
    )
    ReleaseShare.objects.bulk_create(
        [
            ReleaseShare(
                transaction=tx,
                assignment=s["assignment"],
                base_amount=s["base"],
                quality_factor=s["factor"],
                amount=s["amount"],
            )
            for s in parts["shares"]
        ]
    )
    for s in parts["shares"]:
        if s["amount"]:
            notify(
                [s["assignment"].programmer.user],
                "money_released",
                f"وصلت محفظتك حصة من «{project.title}»",
                "شوف المحفظة للتفاصيل.",
                "/me/wallet",
            )


def can_release(user, m: Milestone) -> bool:
    return user.is_staff or m.project.organization.memberships.filter(user=user).exists()


@transaction.atomic
def release_milestone(m: Milestone, actor, request=None) -> Milestone:
    m = (
        Milestone.objects.select_for_update(of=("self",))
        .select_related("project__reviewer_link__reviewer")
        .get(pk=m.pk)
    )
    project = m.project
    _require_paid(project)
    if m.status != MilestoneStatus.APPROVED:
        raise ApiError(409, "not_approved", "المرحلة لازم يعتمدها المشرف أول.")
    if not m.amount:
        raise ApiError(409, "no_amount", "هالمرحلة ما إلها مبلغ؛ يتحرر ويا المتبقي عند الإغلاق.")
    if ledger.balance(escrow(project)) < m.amount:
        raise ApiError(409, "escrow_short", "المبلغ المحجوز أقل من مبلغ المرحلة.")
    _post_release(project, TxKind.MILESTONE_RELEASE, m.amount, f"release:{m.pk}", m, actor)
    m.transition(MilestoneStatus.RELEASED, actor=actor)
    audit("milestone.release", actor=actor, target=m, data={"amount": m.amount}, request=request)
    return m


@transaction.atomic
def settle_on_close(project: Project) -> None:
    """At close: release what's left in escrow, then hand out the quality pool (design 4.3)."""
    project = Project.objects.select_related("reviewer_link__reviewer").get(pk=project.pk)
    if project.category != Category.PAID or not project.currency:
        return
    left = ledger.balance(escrow(project))
    if left > 0 and not ledger.already_posted(f"final:{project.pk}"):
        _post_release(project, TxKind.FINAL_RELEASE, left, f"final:{project.pk}", None, None)
    distribute_pool(project)


def _assignment_factors(project: Project) -> dict:
    out = {}
    rows = (
        ReleaseShare.objects.filter(assignment__project=project)
        .values("assignment_id")
        .annotate(base=Sum("base_amount"), paid=Sum("amount"))
    )
    for r in rows:
        out[r["assignment_id"]] = (r["paid"] / r["base"]) if r["base"] else 1.0
    return out


@transaction.atomic
def distribute_pool(project: Project) -> None:
    key = f"pool:{project.pk}"
    if ledger.already_posted(key):
        return
    acc = pool(project)
    amount = ledger.balance(acc)
    factors = _assignment_factors(project)
    team = list(
        Assignment.objects.filter(pk__in=factors).select_related("programmer__user").order_by("joined_at")
    )
    for a in team:
        Assignment.objects.filter(pk=a.pk).update(quality_factor=round(factors[a.pk], 4))
    if amount <= 0 or not team:
        return
    eligible = [a for a in team if factors[a.pk] >= POOL_THRESHOLD] or team
    each, rest = divmod(amount, len(eligible))
    legs = [Leg(acc, -amount, "توزيع الصندوق")]
    for i, a in enumerate(eligible):
        # The indivisible remainder goes one unit at a time to the first recipients: never to the platform.
        legs.append(
            Leg(wallet(a.programmer.user, project.currency), each + (1 if i < rest else 0), "صندوق الجودة")
        )
    ledger.post(TxKind.QUALITY_POOL, project.currency, legs, key=key, reference=project, project=project)
    for a in eligible:
        notify(
            [a.programmer.user],
            "money_released",
            f"نصيبك من صندوق الجودة لمشروع «{project.title}»",
            "",
            "/me/wallet",
        )


@transaction.atomic
def refund(project: Project, actor, *, amount: int, note: str, request=None) -> None:
    _require_paid(project)
    if project.status not in REFUNDABLE:
        raise ApiError(409, "not_refundable", "الاسترجاع قبل بدء الشغل أو بعد الإلغاء بس.")
    if amount > ledger.balance(escrow(project)):
        raise ApiError(409, "escrow_short", "المبلغ أكبر من المحجوز.")
    ledger.post(
        TxKind.REFUND,
        project.currency,
        [Leg(escrow(project), -amount, "استرجاع"), Leg(ledger.external(project.currency), amount)],
        key=f"refund:{project.pk}:{uuid7()}",
        reference=project,
        project=project,
        memo=note,
        actor=actor,
    )
    if project.priority_queued_at and ledger.balance(escrow(project)) < priority.required_deposit(project):
        priority.leave_queue(project)
    audit(
        "escrow.refund", actor=actor, target=project, data={"amount": amount, "note": note}, request=request
    )
    notify(client_users(project), "refund", f"استرجاع من مبلغ «{project.title}»", note, "/client/projects")


# ---------- payouts ----------


def _fernet() -> Fernet:
    key = (
        settings.PAYOUT_ENCRYPTION_KEY
        or base64.urlsafe_b64encode(
            hashlib.sha256(f"payout:{settings.SECRET_KEY}".encode()).digest()
        ).decode()
    )
    return Fernet(key.encode())


def encrypt(text: str) -> str:
    return _fernet().encrypt(text.encode()).decode()


def decrypt(token: str) -> str:
    return _fernet().decrypt(token.encode()).decode()


def reserved(acc: LedgerAccount) -> int:
    live = [PayoutStatus.REQUESTED, PayoutStatus.APPROVED]
    return acc.payouts.filter(status__in=live).aggregate(s=Sum("amount"))["s"] or 0


def available(acc: LedgerAccount) -> int:
    return ledger.balance(acc) - reserved(acc)


def user_wallets(user) -> list[LedgerAccount]:
    return list(LedgerAccount.objects.filter(owner_user=user).order_by("kind", "currency"))


@transaction.atomic
def request_payout(
    user, *, currency: str, amount: int, method: str, destination: str, reviewer: bool, request=None
):
    acc = wallet(user, currency, reviewer=reviewer)
    acc = LedgerAccount.objects.select_for_update().get(pk=acc.pk)
    if amount > available(acc):
        raise ApiError(409, "insufficient_balance", "الرصيد المتاح أقل من المبلغ.")
    digits = "".join(ch for ch in destination if ch.isalnum())
    p = Payout.objects.create(
        user=user,
        account=acc,
        currency=currency,
        amount=amount,
        method=method,
        destination_encrypted=encrypt(destination),
        destination_hint=f"…{digits[-4:]}" if len(digits) >= 4 else "…",
    )
    audit(
        "payout.request", actor=user, target=p, data={"amount": amount, "currency": currency}, request=request
    )
    notify(admins(), "payout_requested", "طلب سحب جديد", f"{amount} {currency}", "/admin/payments")
    return p


def cancel_payout(p: Payout, user, request=None) -> Payout:
    if p.user_id != user.pk:
        raise ApiError(404, "not_found", "الطلب غير موجود.")
    p.transition(PayoutStatus.CANCELLED, actor=user)
    audit("payout.cancel", actor=user, target=p, request=request)
    return p


@transaction.atomic
def decide_payout(p: Payout, actor, *, to: str, reference: str, note: str, request=None) -> Payout:
    p = Payout.objects.select_for_update().select_related("account", "user").get(pk=p.pk)
    if to == PayoutStatus.PAID:
        if p.status != PayoutStatus.APPROVED:
            raise ApiError(409, "invalid_transition", "الطلب لازم ينوافق عليه أول.")
        if len(reference.strip()) < 3:
            raise ApiError(422, "reference_required", "اكتب رقم الوصل أو الحوالة.")
        ledger.post(
            TxKind.PAYOUT,
            p.currency,
            [Leg(p.account, -p.amount), Leg(ledger.external(p.currency), p.amount)],
            key=f"payout:{p.pk}",
            reference=p,
            memo=reference,
            actor=actor,
        )
        p.paid_at = timezone.now()
    p.reference, p.admin_note, p.decided_by = reference, note, actor
    p.save(update_fields=["reference", "admin_note", "decided_by", "paid_at", "updated_at"])
    p.transition(to, actor=actor, reason=note)
    audit("payout.decide", actor=actor, target=p, data={"to": to}, request=request)
    title = {"approved": "انوافق على طلب السحب", "paid": "انصرف طلب السحب", "rejected": "انرفض طلب السحب"}[to]
    notify([p.user], "payout_" + to, title, note or reference, "/me/wallet")
    return p


# ---------- hiring fee ----------


def record_hiring_fee(hire, actor, reference: str) -> None:
    if not hire.fee_amount or not hire.currency:
        raise ApiError(409, "no_fee", "ماكو رسم محسوب لهالتوظيف.")
    ledger.post(
        TxKind.HIRING_FEE,
        hire.currency,
        [
            Leg(ledger.external(hire.currency), -hire.fee_amount),
            Leg(ledger.platform(hire.currency), hire.fee_amount),
        ],
        key=f"hire_fee:{hire.pk}",
        reference=hire,
        memo=reference,
        actor=actor,
    )
