from django.contrib import admin

from .models import ProgrammerProfile, ProgrammerSkill


class SkillInline(admin.TabularInline):
    model = ProgrammerSkill
    extra = 0
    autocomplete_fields = ("technology",)


@admin.register(ProgrammerProfile)
class ProgrammerProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "public_slug", "level", "status", "total_points", "git_assessment_passed")
    list_filter = ("level", "status", "git_assessment_passed")
    search_fields = ("user__email", "user__full_name", "public_slug", "github_username")
    readonly_fields = ("status", "level", "total_points", "created_at")
    inlines = [SkillInline]
