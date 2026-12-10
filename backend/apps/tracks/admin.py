from django.contrib import admin

from .models import SkillRequest, Track, TrackEnrollment, TrackProject


@admin.register(SkillRequest)
class SkillRequestAdmin(admin.ModelAdmin):
    list_display = ("role_title", "organization", "expected_hires", "status", "track", "created_at")
    list_filter = ("status",)


class TrackProjectInline(admin.TabularInline):
    model = TrackProject
    extra = 0


@admin.register(Track)
class TrackAdmin(admin.ModelAdmin):
    list_display = ("title", "status", "seats", "first_look_until")
    list_filter = ("status",)
    inlines = [TrackProjectInline]


@admin.register(TrackEnrollment)
class TrackEnrollmentAdmin(admin.ModelAdmin):
    list_display = ("track", "programmer", "status", "completed_at")
    list_filter = ("status",)
