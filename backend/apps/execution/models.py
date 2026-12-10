from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.models import BaseModel
from apps.core.state_machine import StateMachineMixin
from apps.profiles.models import ProgrammerProfile
from apps.projects.models import Project


class MilestoneStatus(models.TextChoices):
    PENDING = "pending", "لم تبدأ"
    IN_PROGRESS = "in_progress", "قيد العمل"
    IN_REVIEW = "in_review", "بانتظار المراجعة"
    APPROVED = "approved", "معتمدة"
    RELEASED = "released", "انصرف مبلغها"


class Milestone(StateMachineMixin, BaseModel):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="milestones")
    order = models.PositiveSmallIntegerField()
    title = models.CharField(max_length=150)
    description = models.TextField(max_length=5000, blank=True)
    due_date = models.DateField()
    amount = models.BigIntegerField(null=True, blank=True)  # share of a paid project's price
    status = models.CharField(max_length=12, choices=MilestoneStatus, default=MilestoneStatus.PENDING)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    approved_at = models.DateTimeField(null=True, blank=True)

    TRANSITIONS = {
        "pending": {"in_progress"},
        "in_progress": {"in_review"},
        "in_review": {"approved", "in_progress"},
        "approved": {"released"},
    }

    class Meta:
        ordering = ["order"]
        constraints = [models.UniqueConstraint(fields=["project", "order"], name="milestone_order_unique")]

    def __str__(self) -> str:
        return f"{self.project} / {self.title}"


class TaskStatus(models.TextChoices):
    TODO = "todo", "للعمل"
    IN_PROGRESS = "in_progress", "قيد العمل"
    IN_REVIEW = "in_review", "بانتظار المراجعة"
    DONE = "done", "منجزة"


class Priority(models.TextChoices):
    HIGH = "high", "عالية"
    MEDIUM = "medium", "متوسطة"
    LOW = "low", "منخفضة"


class Task(StateMachineMixin, BaseModel):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="tasks")
    milestone = models.ForeignKey(Milestone, on_delete=models.CASCADE, related_name="tasks")
    number = models.PositiveIntegerField()  # per project, used in branch names: task/<number>-...
    title = models.CharField(max_length=150)
    description = models.TextField(max_length=10000, blank=True)
    status = models.CharField(max_length=12, choices=TaskStatus, default=TaskStatus.TODO)
    assignees = models.ManyToManyField(ProgrammerProfile, blank=True, related_name="tasks")
    priority = models.CharField(max_length=8, choices=Priority, default=Priority.MEDIUM)
    weight = models.PositiveSmallIntegerField(choices=[(1, "1"), (2, "2"), (3, "3")], default=1)
    due_date = models.DateField(null=True, blank=True)
    github_branch = models.CharField(max_length=200, blank=True)
    pr_url = models.URLField(blank=True)
    review_round = models.PositiveSmallIntegerField(default=0)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    approved_at = models.DateTimeField(null=True, blank=True)

    TRANSITIONS = {
        "todo": {"in_progress"},
        "in_progress": {"in_review"},
        "in_review": {"done", "in_progress"},
    }

    class Meta:
        ordering = ["milestone__order", "number"]
        constraints = [models.UniqueConstraint(fields=["project", "number"], name="task_number_unique")]

    def __str__(self) -> str:
        return f"#{self.number} {self.title}"


class TaskComment(BaseModel):
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    body = models.TextField(max_length=5000)

    class Meta:
        ordering = ["created_at"]


class ReviewTarget(models.TextChoices):
    TASK = "task", "تاسك"
    MILESTONE = "milestone", "مرحلة"
    PROJECT = "project", "المشروع النهائي"


class Review(BaseModel):
    """A reviewer's decision on a task, a milestone or the final project. Append-only."""

    class Decision(models.TextChoices):
        APPROVED = "approved", "اعتماد"
        CHANGES_REQUESTED = "changes_requested", "يحتاج تعديل"

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="reviews")
    target_kind = models.CharField(max_length=10, choices=ReviewTarget)
    task = models.ForeignKey(Task, null=True, blank=True, on_delete=models.CASCADE, related_name="reviews")
    milestone = models.ForeignKey(
        Milestone, null=True, blank=True, on_delete=models.CASCADE, related_name="reviews"
    )
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    decision = models.CharField(max_length=20, choices=Decision)
    round = models.PositiveSmallIntegerField(default=1)
    comments = models.TextField(max_length=5000, blank=True)
    rating = models.PositiveSmallIntegerField(null=True, blank=True)  # 1–5

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                name="review_rating_range", condition=Q(rating__isnull=True) | Q(rating__gte=1, rating__lte=5)
            ),
        ]


class ActivityKind(models.TextChoices):
    PUSH = "push", "Push"
    PULL_REQUEST = "pull_request", "Pull request"
    REVIEW = "review", "PR review"


class GitHubActivity(BaseModel):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="github_activity")
    task = models.ForeignKey(Task, null=True, blank=True, on_delete=models.SET_NULL, related_name="activity")
    delivery_id = models.CharField(max_length=64)  # X-GitHub-Delivery, for idempotency
    kind = models.CharField(max_length=15, choices=ActivityKind)
    action = models.CharField(max_length=30, blank=True)
    actor_github = models.CharField(max_length=40, blank=True)
    title = models.CharField(max_length=300, blank=True)
    url = models.URLField(max_length=500, blank=True)
    sha = models.CharField(max_length=40, blank=True)
    pr_number = models.PositiveIntegerField(null=True, blank=True)
    branch = models.CharField(max_length=200, blank=True)
    occurred_at = models.DateTimeField()

    class Meta:
        ordering = ["-occurred_at"]
        constraints = [
            models.UniqueConstraint(fields=["delivery_id", "sha", "kind"], name="activity_delivery_unique"),
        ]


class RepoAccess(BaseModel):
    """Who we invited to a project's repository, so access can be revoked reliably."""

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="repo_access")
    programmer = models.ForeignKey(ProgrammerProfile, on_delete=models.CASCADE, related_name="repo_access")
    github_username = models.CharField(max_length=39)
    granted_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    last_error = models.CharField(max_length=500, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["project", "programmer"], name="repo_access_unique"),
        ]
