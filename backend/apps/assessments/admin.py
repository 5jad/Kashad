from django.contrib import admin

from .models import Assessment, AssessmentSkillScore, AssessmentTask


@admin.register(AssessmentTask)
class AssessmentTaskAdmin(admin.ModelAdmin):
    list_display = ("title", "kind", "time_limit_minutes", "is_active")
    list_filter = ("kind", "is_active")
    filter_horizontal = ("technologies",)


class SkillScoreInline(admin.TabularInline):
    model = AssessmentSkillScore
    extra = 0
    readonly_fields = ("technology", "score")


@admin.register(Assessment)
class AssessmentAdmin(admin.ModelAdmin):
    list_display = ("programmer", "kind", "status", "score", "passed", "started_at", "submitted_at")
    list_filter = ("kind", "status", "passed")
    search_fields = ("programmer__user__email", "programmer__public_slug")
    # Grading goes through the API so that every rule (own attempt, skills, profile activation) applies.
    readonly_fields = [f.name for f in Assessment._meta.fields]
    inlines = [SkillScoreInline]

    def has_add_permission(self, request):
        return False
