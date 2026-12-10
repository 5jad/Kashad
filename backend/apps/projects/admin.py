from django.contrib import admin

from .models import AdminReviewNote, Application, Assignment, PricingConfig, Project, ProjectSeat


@admin.register(PricingConfig)
class PricingConfigAdmin(admin.ModelAdmin):
    list_display = ("currency", "min_price_beginner", "min_price_intermediate", "updated_at")


class SeatInline(admin.TabularInline):
    model = ProjectSeat
    extra = 0
    fields = ("role_title", "is_lead", "required_level", "weight_percent", "amount", "status")
    readonly_fields = ("amount", "status")


class NoteInline(admin.TabularInline):
    model = AdminReviewNote
    extra = 0
    readonly_fields = ("author", "decision", "note", "created_at")
    can_delete = False


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ("title", "category", "mode", "status", "organization", "published_at")
    list_filter = ("status", "category", "mode", "difficulty")
    search_fields = ("title", "organization__name")
    # Status moves only through the API so every change is validated and recorded.
    readonly_fields = ("status", "submitted_at", "published_at", "created_by")
    inlines = [SeatInline, NoteInline]


@admin.register(Application)
class ApplicationAdmin(admin.ModelAdmin):
    list_display = ("programmer", "project", "seat", "status", "ranking_score", "created_at")
    list_filter = ("status",)
    readonly_fields = [f.name for f in Application._meta.fields]

    def has_add_permission(self, request):
        return False


@admin.register(Assignment)
class AssignmentAdmin(admin.ModelAdmin):
    list_display = ("programmer", "project", "seat", "role", "status", "joined_at")
    list_filter = ("status",)
    readonly_fields = [f.name for f in Assignment._meta.fields]

    def has_add_permission(self, request):
        return False
