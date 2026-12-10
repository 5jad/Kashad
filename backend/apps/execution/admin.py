from django.contrib import admin

from .models import GitHubActivity, Milestone, RepoAccess, Review, Task


@admin.register(Milestone)
class MilestoneAdmin(admin.ModelAdmin):
    list_display = ("project", "order", "title", "due_date", "status")
    list_filter = ("status",)
    readonly_fields = ("status", "approved_by", "approved_at")


@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):
    list_display = ("project", "number", "title", "status", "review_round")
    list_filter = ("status",)
    search_fields = ("title", "project__title")
    readonly_fields = ("status", "approved_by", "approved_at", "review_round")


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ("project", "target_kind", "decision", "rating", "reviewer", "created_at")
    list_filter = ("target_kind", "decision")
    readonly_fields = [f.name for f in Review._meta.fields]

    def has_add_permission(self, request):
        return False


@admin.register(GitHubActivity)
class GitHubActivityAdmin(admin.ModelAdmin):
    list_display = ("project", "kind", "actor_github", "title", "occurred_at")
    list_filter = ("kind",)


@admin.register(RepoAccess)
class RepoAccessAdmin(admin.ModelAdmin):
    list_display = ("project", "github_username", "granted_at", "revoked_at", "last_error")
