from django.contrib import admin

from .models import MetricsSnapshot, ReviewAudit, ReviewerStats


@admin.register(ReviewAudit)
class ReviewAuditAdmin(admin.ModelAdmin):
    list_display = ("review", "selected_reason", "agrees", "auditor", "decided_at")
    list_filter = ("selected_reason", "agrees")


@admin.register(ReviewerStats)
class ReviewerStatsAdmin(admin.ModelAdmin):
    list_display = ("reviewer", "quality_score", "audited_count", "audit_agree_rate", "suspended_at")


admin.site.register(MetricsSnapshot)
