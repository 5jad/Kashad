"""The only code that writes ledger rows. Everything that moves money goes through post()."""

from dataclasses import dataclass

from django.contrib.contenttypes.models import ContentType
from django.db import IntegrityError, transaction
from django.db.models import Sum

from apps.core.errors import ApiError

from .models import NON_NEGATIVE, AccountKind, LedgerAccount, LedgerEntry, LedgerTransaction


class LedgerError(Exception):
    pass


@dataclass
class Leg:
    account: LedgerAccount
    amount: int
    note: str = ""


def account(kind: str, currency: str, *, user=None, project=None) -> LedgerAccount:
    acc, _ = LedgerAccount.objects.get_or_create(
        kind=kind, currency=currency, owner_user=user, project=project
    )
    return acc


def external(currency: str) -> LedgerAccount:
    return account(AccountKind.EXTERNAL, currency)


def platform(currency: str) -> LedgerAccount:
    return account(AccountKind.PLATFORM_REVENUE, currency)


def balance(acc: LedgerAccount) -> int:
    return acc.entries.aggregate(s=Sum("amount"))["s"] or 0


def already_posted(key: str) -> bool:
    return LedgerTransaction.objects.filter(idempotency_key=key).exists()


@transaction.atomic
def post(
    kind: str,
    currency: str,
    legs: list[Leg],
    *,
    key: str,
    reference=None,
    project=None,
    memo: str = "",
    data: dict | None = None,
    actor=None,
) -> LedgerTransaction:
    legs = [leg for leg in legs if leg.amount != 0]
    if len(legs) < 2:
        raise LedgerError("a transaction needs at least two non-zero legs")
    if any(not isinstance(leg.amount, int) or isinstance(leg.amount, bool) for leg in legs):
        raise LedgerError("amounts must be integers in the smallest unit")
    if sum(leg.amount for leg in legs) != 0:
        raise LedgerError("legs must sum to zero")
    if any(leg.account.currency != currency for leg in legs):
        raise LedgerError("all legs must be in the transaction currency")
    if already_posted(key):
        raise ApiError(409, "already_posted", "هالحركة المالية متسجلة من قبل.")

    # Lock every account touched, in a stable order, so concurrent posts can't overdraw.
    ids = sorted({leg.account.pk for leg in legs}, key=str)
    locked = {a.pk: a for a in LedgerAccount.objects.select_for_update().filter(pk__in=ids)}
    try:
        with transaction.atomic():
            tx = LedgerTransaction.objects.create(
                kind=kind,
                currency=currency,
                idempotency_key=key,
                content_type=ContentType.objects.get_for_model(reference) if reference is not None else None,
                object_id=str(reference.pk) if reference is not None else "",
                project=project,
                memo=memo,
                data=data or {},
                created_by=actor if getattr(actor, "is_authenticated", False) else None,
            )
    except IntegrityError as exc:  # lost a race on the same key
        raise ApiError(409, "already_posted", "هالحركة المالية متسجلة من قبل.") from exc
    LedgerEntry.objects.bulk_create(
        [LedgerEntry(transaction=tx, account=leg.account, amount=leg.amount, note=leg.note) for leg in legs]
    )
    for acc in locked.values():
        if acc.kind in NON_NEGATIVE and balance(acc) < 0:
            raise LedgerError(f"{acc} would go negative")
    return tx
