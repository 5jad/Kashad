"""Double-entry ledger (design 4.2). Money is an integer in the currency's smallest unit; never a float."""

from django.conf import settings
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db import models
from django.db.models import Q

from apps.core.models import BaseModel
from apps.core.money import Currency
from apps.core.state_machine import StateMachineMixin
from apps.projects.models import Project


class AccountKind(models.TextChoices):
    CLIENT_ESCROW = "client_escrow", "مبلغ محجوز للمشروع"
    PROGRAMMER_WALLET = "programmer_wallet", "محفظة مبرمج"
    REVIEWER_WALLET = "reviewer_wallet", "محفظة مراجع"
    PLATFORM_REVENUE = "platform_revenue", "إيرادات المنصة"
    QUALITY_POOL = "quality_pool", "صندوق الجودة"
    EXTERNAL = "external", "خارج المنصة"


# Accounts whose balance can never go below zero. Only "external" mirrors the outside world.
NON_NEGATIVE = {
    AccountKind.CLIENT_ESCROW,
    AccountKind.PROGRAMMER_WALLET,
    AccountKind.REVIEWER_WALLET,
    AccountKind.PLATFORM_REVENUE,
    AccountKind.QUALITY_POOL,
}
WALLETS = {AccountKind.PROGRAMMER_WALLET, AccountKind.REVIEWER_WALLET}


class LedgerAccount(BaseModel):
    kind = models.CharField(max_length=20, choices=AccountKind)
    owner_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="ledger_accounts",
    )
    project = models.ForeignKey(
        Project, null=True, blank=True, on_delete=models.PROTECT, related_name="ledger_accounts"
    )
    currency = models.CharField(max_length=3, choices=Currency)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["kind", "owner_user", "project", "currency"],
                nulls_distinct=False,
                name="ledger_account_unique",
            ),
            models.CheckConstraint(
                name="ledger_account_owner_matches_kind",
                condition=(
                    Q(
                        kind__in=["programmer_wallet", "reviewer_wallet"],
                        owner_user__isnull=False,
                        project__isnull=True,
                    )
                    | Q(
                        kind__in=["client_escrow", "quality_pool"],
                        owner_user__isnull=True,
                        project__isnull=False,
                    )
                    | Q(
                        kind__in=["platform_revenue", "external"],
                        owner_user__isnull=True,
                        project__isnull=True,
                    )
                ),
            ),
        ]

    def __str__(self) -> str:
        return f"{self.kind}:{self.owner_user_id or self.project_id or '-'}:{self.currency}"


class TxKind(models.TextChoices):
    DEPOSIT = "deposit", "إيداع"
    MILESTONE_RELEASE = "milestone_release", "تحرير مرحلة"
    FINAL_RELEASE = "final_release", "تحرير المتبقي"
    QUALITY_POOL = "quality_pool", "توزيع صندوق الجودة"
    REFUND = "refund", "استرجاع"
    PAYOUT = "payout", "سحب"
    HIRING_FEE = "hiring_fee", "رسم توظيف"
    PRIORITY_FEE = "priority_fee", "رسم أولوية"


class LedgerTransaction(BaseModel):
    kind = models.CharField(max_length=20, choices=TxKind)
    currency = models.CharField(max_length=3, choices=Currency)
    # Same key twice = same money movement: the second attempt is refused, never doubled.
    idempotency_key = models.CharField(max_length=120, unique=True)
    content_type = models.ForeignKey(ContentType, null=True, blank=True, on_delete=models.PROTECT)
    object_id = models.CharField(max_length=64, blank=True)
    reference = GenericForeignKey("content_type", "object_id")
    project = models.ForeignKey(Project, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    memo = models.CharField(max_length=300, blank=True)
    data = models.JSONField(default=dict, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["-created_at"]


class LedgerEntry(BaseModel):
    """Positive = debit (money arrives in the account), negative = credit. Each transaction sums to zero."""

    transaction = models.ForeignKey(LedgerTransaction, on_delete=models.PROTECT, related_name="entries")
    account = models.ForeignKey(LedgerAccount, on_delete=models.PROTECT, related_name="entries")
    amount = models.BigIntegerField()
    note = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["created_at"]
        constraints = [models.CheckConstraint(name="ledger_entry_nonzero", condition=~Q(amount=0))]


class DepositStatus(models.TextChoices):
    PENDING = "pending", "بانتظار التأكيد"
    CONFIRMED = "confirmed", "مؤكد"
    REJECTED = "rejected", "مرفوض"


class Deposit(StateMachineMixin, BaseModel):
    """A client says it paid (manual transfer, phase 1–2). The administration confirms the real amount."""

    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name="deposits")
    submitted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    currency = models.CharField(max_length=3, choices=Currency)
    declared_amount = models.BigIntegerField()
    confirmed_amount = models.BigIntegerField(null=True, blank=True)
    method = models.CharField(max_length=20)
    reference = models.CharField(max_length=120)  # receipt / transfer number
    note = models.CharField(max_length=1000, blank=True)
    status = models.CharField(
        max_length=10, choices=DepositStatus, default=DepositStatus.PENDING, db_index=True
    )
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    admin_note = models.CharField(max_length=1000, blank=True)

    TRANSITIONS = {"pending": {"confirmed", "rejected"}}

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.CheckConstraint(name="deposit_positive", condition=Q(declared_amount__gt=0))]


class PayoutStatus(models.TextChoices):
    REQUESTED = "requested", "مطلوب"
    APPROVED = "approved", "موافق عليه"
    PAID = "paid", "مدفوع"
    REJECTED = "rejected", "مرفوض"
    CANCELLED = "cancelled", "ملغي"


class PayoutMethod(models.TextChoices):
    ZAINCASH = "zaincash", "زين كاش"
    FASTPAY = "fastpay", "FastPay"
    QICARD = "qicard", "كي كارد"
    BANK = "bank", "تحويل بنكي"
    MANUAL = "manual", "يدوي"


class Payout(StateMachineMixin, BaseModel):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="payouts")
    account = models.ForeignKey(LedgerAccount, on_delete=models.PROTECT, related_name="payouts")
    currency = models.CharField(max_length=3, choices=Currency)
    amount = models.BigIntegerField()
    method = models.CharField(max_length=10, choices=PayoutMethod)
    destination_encrypted = models.TextField()  # Fernet; never returned in full
    destination_hint = models.CharField(max_length=40)  # e.g. "…4821" for the UI
    status = models.CharField(
        max_length=10, choices=PayoutStatus, default=PayoutStatus.REQUESTED, db_index=True
    )
    reference = models.CharField(max_length=120, blank=True)
    admin_note = models.CharField(max_length=1000, blank=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    paid_at = models.DateTimeField(null=True, blank=True)

    TRANSITIONS = {
        "requested": {"approved", "rejected", "cancelled"},
        "approved": {"paid", "rejected"},
    }

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.CheckConstraint(name="payout_positive", condition=Q(amount__gt=0))]


class ReleaseShare(BaseModel):
    """What one programmer got from one release and the quality factor used; feeds the pool split."""

    transaction = models.ForeignKey(LedgerTransaction, on_delete=models.PROTECT, related_name="shares")
    assignment = models.ForeignKey(
        "projects.Assignment", on_delete=models.PROTECT, related_name="release_shares"
    )
    base_amount = models.BigIntegerField()  # before the quality factor
    quality_factor = models.FloatField()
    amount = models.BigIntegerField()


class ExchangeRate(BaseModel):
    """IQD per one USD, for reports only. Money is never converted between currencies (design 4.1)."""

    effective_on = models.DateField(unique=True)
    iqd_per_usd = models.PositiveIntegerField()
    source = models.CharField(max_length=120, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-effective_on"]
