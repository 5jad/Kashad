from django.contrib import admin

from .models import AIPreReview, AIUsage


@admin.register(AIUsage)
class AIUsageAdmin(admin.ModelAdmin):
    list_display = ("created_at", "kind", "model", "user", "input_tokens", "output_tokens", "cost_usd", "ok")
    list_filter = ("kind", "model", "ok")
    readonly_fields = [f.name for f in AIUsage._meta.fields]


@admin.register(AIPreReview)
class AIPreReviewAdmin(admin.ModelAdmin):
    list_display = ("created_at", "task", "round", "status", "verdict", "severity_max")
    list_filter = ("status", "verdict")
