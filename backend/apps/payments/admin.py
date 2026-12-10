from django.contrib import admin

from .models import Deposit, LedgerAccount, LedgerEntry, LedgerTransaction, Payout


class ReadOnly(admin.ModelAdmin):
    """The ledger is append-only: nobody edits or deletes rows, not even from the Django admin."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class EntryInline(admin.TabularInline):
    model = LedgerEntry
    extra = 0
    can_delete = False

    def has_change_permission(self, request, obj=None):
        return False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(LedgerTransaction)
class TransactionAdmin(ReadOnly):
    list_display = ("kind", "currency", "project", "idempotency_key", "created_at")
    list_filter = ("kind", "currency")
    inlines = [EntryInline]


@admin.register(LedgerAccount)
class AccountAdmin(ReadOnly):
    list_display = ("kind", "currency", "owner_user", "project")
    list_filter = ("kind", "currency")


@admin.register(Deposit)
class DepositAdmin(ReadOnly):
    list_display = ("project", "declared_amount", "confirmed_amount", "currency", "status", "created_at")
    list_filter = ("status",)


@admin.register(Payout)
class PayoutAdmin(ReadOnly):
    list_display = ("user", "amount", "currency", "method", "status", "created_at")
    list_filter = ("status",)
    exclude = ("destination_encrypted",)
