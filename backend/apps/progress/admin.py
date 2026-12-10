from django.contrib import admin, messages
from django.utils import timezone

from .models import Certificate, LevelChange, PointsEntry, Rating


@admin.register(Certificate)
class CertificateAdmin(admin.ModelAdmin):
    list_display = (
        "verification_code",
        "programmer_name",
        "public_title",
        "points",
        "issued_at",
        "revoked_at",
    )
    search_fields = ("verification_code", "programmer_name", "public_title")
    list_filter = ("category", "difficulty")
    readonly_fields = [f.name for f in Certificate._meta.fields if f.name not in {"revoked_reason"}]
    actions = ["revoke"]

    @admin.action(description="إلغاء الشهادات المحددة")
    def revoke(self, request, queryset):
        n = queryset.filter(revoked_at__isnull=True).update(revoked_at=timezone.now())
        messages.info(request, f"انلغت {n} شهادة. اكتب السبب بحقل revoked_reason لكل شهادة.")


@admin.register(PointsEntry)
class PointsEntryAdmin(admin.ModelAdmin):
    list_display = ("programmer", "kind", "points", "project", "created_at")
    list_filter = ("kind",)
    readonly_fields = ("breakdown",)


admin.site.register(Rating)
admin.site.register(LevelChange)
