from django.contrib import admin

from .models import CandidateView, EngagementRequest, Hire


@admin.register(EngagementRequest)
class EngagementAdmin(admin.ModelAdmin):
    list_display = ("organization", "programmer", "kind", "status", "expires_at")
    list_filter = ("status", "kind")


@admin.register(Hire)
class HireAdmin(admin.ModelAdmin):
    list_display = ("organization", "programmer", "source", "status", "fee_amount", "currency", "start_date")
    list_filter = ("status", "source")


@admin.register(CandidateView)
class CandidateViewAdmin(admin.ModelAdmin):
    list_display = ("organization", "programmer", "context", "anonymized", "created_at")
    list_filter = ("context", "anonymized")
