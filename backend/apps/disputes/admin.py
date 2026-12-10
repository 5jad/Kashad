from django.contrib import admin

from .models import Dispute, DisputeMessage


class MessageInline(admin.TabularInline):
    model = DisputeMessage
    extra = 0
    readonly_fields = ("author", "body", "created_at")


@admin.register(Dispute)
class DisputeAdmin(admin.ModelAdmin):
    list_display = ("project", "reason_kind", "status", "outcome", "against", "created_at")
    list_filter = ("status", "reason_kind", "outcome")
    inlines = [MessageInline]
