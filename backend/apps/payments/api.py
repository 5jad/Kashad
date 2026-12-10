from datetime import datetime
from typing import Literal
from uuid import UUID

from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404
from ninja import Router, Schema, Status
from pydantic import Field

from apps.accounts.permissions import RoleAuth, admin_only, authenticated
from apps.core import ratelimit
from apps.core.audit import audit
from apps.core.errors import ApiError
from apps.execution.models import Milestone
from apps.projects.models import Project

from . import ledger, services
from .models import AccountKind, Deposit, LedgerAccount, LedgerEntry, Payout

router = Router(tags=["payments"])
admin_router = Router(tags=["payments-admin"], auth=admin_only)
client_only = RoleAuth("client")

Method = Literal["zaincash", "fastpay", "qicard", "bank", "manual"]


def _client_project(user, project_id) -> Project:
    p = Project.objects.filter(pk=project_id, organization__memberships__user=user).first()
    if p is None and user.is_staff:
        p = Project.objects.filter(pk=project_id).first()
    if p is None:
        raise ApiError(404, "not_found", "المشروع غير موجود.")
    return p


# ---------- escrow & deposits ----------


class DepositIn(Schema):
    amount: int = Field(gt=0)
    method: Method
    reference: str = Field(min_length=3, max_length=120)
    note: str = Field(default="", max_length=1000)


class DepositOut(Schema):
    id: UUID
    project_id: UUID
    project_title: str
    currency: str
    declared_amount: int
    confirmed_amount: int | None
    method: str
    reference: str
    note: str
    status: str
    admin_note: str
    submitted_by: str
    created_at: datetime


def _deposit(d: Deposit) -> dict:
    return {
        "id": d.pk,
        "project_id": d.project_id,
        "project_title": d.project.title,
        "currency": d.currency,
        "declared_amount": d.declared_amount,
        "confirmed_amount": d.confirmed_amount,
        "method": d.method,
        "reference": d.reference,
        "note": d.note,
        "status": d.status,
        "admin_note": d.admin_note,
        "submitted_by": d.submitted_by.full_name,
        "created_at": d.created_at,
    }


class MovementOut(Schema):
    kind: str
    kind_label: str
    amount: int  # signed, from the point of view of the account shown
    memo: str
    created_at: datetime


class EscrowOut(Schema):
    currency: str
    price: int
    held: int
    deposited: int
    released: int
    refunded: int
    pool: int
    deposits: list[DepositOut]
    movements: list[MovementOut]


def _movements(acc: LedgerAccount) -> list[dict]:
    rows = LedgerEntry.objects.filter(account=acc).select_related("transaction").order_by("-created_at")[:200]
    return [
        {
            "kind": e.transaction.kind,
            "kind_label": e.transaction.get_kind_display(),
            "amount": e.amount,
            "memo": e.note or e.transaction.memo,
            "created_at": e.created_at,
        }
        for e in rows
    ]


@router.get("/projects/{project_id}/escrow", response=EscrowOut, auth=authenticated)
def project_escrow(request, project_id: UUID):
    p = _client_project(request.auth, project_id)
    if p.category != "paid" or not p.currency:
        raise ApiError(404, "not_found", "هالمشروع مو مدفوع.")
    acc = services.escrow(p)
    entries = LedgerEntry.objects.filter(account=acc)
    total = lambda q: -(entries.filter(q).aggregate(s=Sum("amount"))["s"] or 0)  # noqa: E731
    return {
        "currency": p.currency,
        "price": p.price_amount or 0,
        "held": ledger.balance(acc),
        "deposited": -total(Q(transaction__kind="deposit")),
        "released": total(Q(transaction__kind__in=["milestone_release", "final_release"])),
        "refunded": total(Q(transaction__kind="refund")),
        "pool": ledger.balance(services.pool(p)),
        "deposits": [_deposit(d) for d in p.deposits.select_related("project", "submitted_by")],
        "movements": _movements(acc),
    }


@router.post("/projects/{project_id}/deposits", response={201: DepositOut}, auth=client_only)
def submit_deposit(request, project_id: UUID, payload: DepositIn):
    p = _client_project(request.auth, project_id)
    ratelimit.hit(f"deposit:{request.auth.pk}", limit=10, window_seconds=3600)
    d = services.submit_deposit(
        p,
        request.auth,
        amount=payload.amount,
        method=payload.method,
        reference=payload.reference,
        note=payload.note,
        request=request,
    )
    return Status(201, _deposit(d))


@router.post("/milestones/{milestone_id}/release", auth=authenticated)
def release(request, milestone_id: UUID):
    m = get_object_or_404(Milestone.objects.select_related("project__organization"), pk=milestone_id)
    if not services.can_release(request.auth, m):
        raise ApiError(404, "not_found", "المرحلة غير موجودة.")
    services.release_milestone(m, request.auth, request=request)
    return {"status": "released"}


# ---------- wallets ----------


class WalletOut(Schema):
    kind: str
    currency: str
    balance: int
    reserved: int
    available: int


@router.get("/me/wallets", response=list[WalletOut], auth=authenticated)
def my_wallets(request):
    out = []
    for acc in services.user_wallets(request.auth):
        bal, res = ledger.balance(acc), services.reserved(acc)
        out.append(
            {
                "kind": acc.kind,
                "currency": acc.currency,
                "balance": bal,
                "reserved": res,
                "available": bal - res,
            }
        )
    return out


class LedgerRowOut(MovementOut):
    wallet: str
    currency: str
    project_title: str | None


@router.get("/me/ledger", response=list[LedgerRowOut], auth=authenticated)
def my_ledger(request):
    rows = (
        LedgerEntry.objects.filter(account__owner_user=request.auth)
        .select_related("transaction__project", "account")
        .order_by("-created_at")[:300]
    )
    return [
        {
            "kind": e.transaction.kind,
            "kind_label": e.transaction.get_kind_display(),
            "amount": e.amount,
            "memo": e.note or e.transaction.memo,
            "created_at": e.created_at,
            "wallet": e.account.kind,
            "currency": e.account.currency,
            "project_title": e.transaction.project.title if e.transaction.project else None,
        }
        for e in rows
    ]


class PayoutIn(Schema):
    currency: Literal["IQD", "USD"]
    amount: int = Field(gt=0)
    method: Method
    destination: str = Field(min_length=4, max_length=200)
    wallet: Literal["programmer_wallet", "reviewer_wallet"] = "programmer_wallet"


class PayoutOut(Schema):
    id: UUID
    user_name: str
    currency: str
    amount: int
    method: str
    destination_hint: str
    status: str
    reference: str
    admin_note: str
    created_at: datetime
    paid_at: datetime | None


def _payout(p: Payout) -> dict:
    return {
        "id": p.pk,
        "user_name": p.user.full_name,
        "currency": p.currency,
        "amount": p.amount,
        "method": p.method,
        "destination_hint": p.destination_hint,
        "status": p.status,
        "reference": p.reference,
        "admin_note": p.admin_note,
        "created_at": p.created_at,
        "paid_at": p.paid_at,
    }


@router.get("/me/payouts", response=list[PayoutOut], auth=authenticated)
def my_payouts(request):
    return [_payout(p) for p in Payout.objects.filter(user=request.auth).select_related("user")]


@router.post("/me/payouts", response={201: PayoutOut}, auth=authenticated)
def request_payout(request, payload: PayoutIn):
    ratelimit.hit(f"payout:{request.auth.pk}", limit=5, window_seconds=24 * 3600)
    p = services.request_payout(
        request.auth,
        currency=payload.currency,
        amount=payload.amount,
        method=payload.method,
        destination=payload.destination,
        reviewer=payload.wallet == AccountKind.REVIEWER_WALLET,
        request=request,
    )
    return Status(201, _payout(p))


@router.post("/me/payouts/{payout_id}/cancel", response=PayoutOut, auth=authenticated)
def cancel_payout(request, payout_id: UUID):
    p = get_object_or_404(Payout.objects.select_related("user"), pk=payout_id, user=request.auth)
    services.cancel_payout(p, request.auth, request=request)
    return _payout(p)


# ---------- admin ----------


@admin_router.get("/payments/deposits", response=list[DepositOut])
def admin_deposits(request, status: str | None = None):
    qs = Deposit.objects.select_related("project", "submitted_by")
    if status:
        qs = qs.filter(status=status)
    return [_deposit(d) for d in qs[:200]]


class ConfirmIn(Schema):
    amount: int = Field(gt=0)
    note: str = Field(default="", max_length=1000)


class NoteIn(Schema):
    note: str = Field(min_length=5, max_length=1000)


@admin_router.post("/payments/deposits/{deposit_id}/confirm", response=DepositOut)
def admin_confirm_deposit(request, deposit_id: UUID, payload: ConfirmIn):
    d = get_object_or_404(Deposit, pk=deposit_id)
    services.confirm_deposit(d, request.auth, amount=payload.amount, note=payload.note, request=request)
    return _deposit(Deposit.objects.select_related("project", "submitted_by").get(pk=d.pk))


@admin_router.post("/payments/deposits/{deposit_id}/reject", response=DepositOut)
def admin_reject_deposit(request, deposit_id: UUID, payload: NoteIn):
    d = get_object_or_404(Deposit.objects.select_related("project", "submitted_by"), pk=deposit_id)
    services.reject_deposit(d, request.auth, payload.note, request=request)
    return _deposit(d)


@admin_router.get("/payments/payouts", response=list[PayoutOut])
def admin_payouts(request, status: str | None = None):
    qs = Payout.objects.select_related("user")
    if status:
        qs = qs.filter(status=status)
    return [_payout(p) for p in qs[:200]]


@admin_router.get("/payments/payouts/{payout_id}/destination")
def admin_payout_destination(request, payout_id: UUID):
    p = get_object_or_404(Payout, pk=payout_id)
    audit("payout.view_destination", actor=request.auth, target=p, request=request)
    return {"destination": services.decrypt(p.destination_encrypted)}


class PayoutDecideIn(Schema):
    to: Literal["approved", "paid", "rejected"]
    reference: str = Field(default="", max_length=120)
    note: str = Field(default="", max_length=1000)


@admin_router.post("/payments/payouts/{payout_id}/decide", response=PayoutOut)
def admin_decide_payout(request, payout_id: UUID, payload: PayoutDecideIn):
    p = get_object_or_404(Payout, pk=payout_id)
    services.decide_payout(
        p, request.auth, to=payload.to, reference=payload.reference, note=payload.note, request=request
    )
    return _payout(Payout.objects.select_related("user").get(pk=p.pk))


class RefundIn(Schema):
    amount: int = Field(gt=0)
    note: str = Field(min_length=5, max_length=1000)


@admin_router.post("/payments/projects/{project_id}/refund")
def admin_refund(request, project_id: UUID, payload: RefundIn):
    p = get_object_or_404(Project, pk=project_id)
    services.refund(p, request.auth, amount=payload.amount, note=payload.note, request=request)
    return {"held": ledger.balance(services.escrow(p))}


@admin_router.post("/payments/projects/{project_id}/settle")
def admin_settle(request, project_id: UUID):
    """Retry the close-time settlement (it is idempotent)."""
    p = get_object_or_404(Project, pk=project_id)
    if p.status != "closed":
        raise ApiError(409, "not_closed", "المشروع بعده ما انغلق.")
    services.settle_on_close(p)
    return {"held": ledger.balance(services.escrow(p)), "pool": ledger.balance(services.pool(p))}


class TotalsOut(Schema):
    currency: str
    platform_revenue: int
    escrow: int
    quality_pools: int
    wallets: int
    external: int
    balanced: bool  # every entry ever written sums to zero


class UnsettledOut(Schema):
    project_id: UUID
    title: str
    currency: str
    escrow: int
    pool: int


class SummaryOut(Schema):
    totals: list[TotalsOut]
    unsettled: list[UnsettledOut]  # closed projects still holding money: retry settle
    pending_deposits: int
    pending_payouts: int


@admin_router.get("/payments/summary", response=SummaryOut)
def admin_summary(request):
    totals = []
    for cur in ("IQD", "USD"):
        e = LedgerEntry.objects.filter(account__currency=cur)
        by = {r["account__kind"]: r["s"] for r in e.values("account__kind").annotate(s=Sum("amount"))}
        totals.append(
            {
                "currency": cur,
                "platform_revenue": by.get("platform_revenue", 0),
                "escrow": by.get("client_escrow", 0),
                "quality_pools": by.get("quality_pool", 0),
                "wallets": by.get("programmer_wallet", 0) + by.get("reviewer_wallet", 0),
                "external": by.get("external", 0),
                "balanced": sum(by.values()) == 0,
            }
        )
    unsettled = []
    held = (
        LedgerAccount.objects.filter(kind__in=["client_escrow", "quality_pool"], project__status="closed")
        .annotate(s=Sum("entries__amount"))
        .filter(s__gt=0)
        .select_related("project")
    )
    seen = {}
    for acc in held:
        row = seen.setdefault(
            acc.project_id,
            {
                "project_id": acc.project_id,
                "title": acc.project.title,
                "currency": acc.currency,
                "escrow": 0,
                "pool": 0,
            },
        )
        row["escrow" if acc.kind == "client_escrow" else "pool"] = acc.s
    unsettled = list(seen.values())
    return {
        "totals": totals,
        "unsettled": unsettled,
        "pending_deposits": Deposit.objects.filter(status="pending").count(),
        "pending_payouts": Payout.objects.filter(status__in=["requested", "approved"]).count(),
    }
