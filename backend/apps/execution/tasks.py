import logging

from celery import shared_task
from django.utils import timezone

from apps.projects.models import AssignmentStatus, Project

from . import github
from .models import RepoAccess

log = logging.getLogger(__name__)


@shared_task(autoretry_for=(github.GitHubError,), retry_backoff=60, max_retries=5)
def setup_repo(project_id: str) -> str:
    """Create the project's private repository (once) and invite the active team."""
    if not github.enabled():
        return "github disabled"
    project = Project.objects.get(pk=project_id)
    if not project.github_repo:
        project.github_repo = github.create_repo(project)
        project.save(update_fields=["github_repo", "updated_at"])
    sync_access(project_id)
    return project.github_repo


@shared_task(autoretry_for=(github.GitHubError,), retry_backoff=60, max_retries=5)
def sync_access(project_id: str) -> None:
    """Invite active programmers; revoke everyone else (withdrawn, replaced, delivered projects)."""
    if not github.enabled():
        return
    project = Project.objects.get(pk=project_id)
    if not project.github_repo:
        return
    # Access lasts through the warranty window so the team can fix bugs; it ends when the project closes.
    still_working = project.status in {
        "in_progress",
        "at_risk",
        "final_review",
        "delivered",
        "rated",
        "warranty",
    }
    active = (
        {
            a.programmer_id: a.programmer
            for a in project.assignments.select_related("programmer").filter(status=AssignmentStatus.ACTIVE)
        }
        if still_working
        else {}
    )

    for profile in active.values():
        access, _ = RepoAccess.objects.get_or_create(
            project=project, programmer=profile, defaults={"github_username": profile.github_username}
        )
        if access.granted_at and not access.revoked_at:
            continue
        if not profile.github_username:
            access.last_error = "no_github_username"
            access.save(update_fields=["last_error", "updated_at"])
            continue
        github.invite(project.github_repo, profile.github_username)
        access.github_username = profile.github_username
        access.granted_at, access.revoked_at, access.last_error = timezone.now(), None, ""
        access.save()

    for access in RepoAccess.objects.filter(
        project=project, revoked_at__isnull=True, granted_at__isnull=False
    ):
        if access.programmer_id not in active:
            github.revoke(project.github_repo, access.github_username)
            access.revoked_at = timezone.now()
            access.save(update_fields=["revoked_at", "updated_at"])


@shared_task(autoretry_for=(github.GitHubError,), retry_backoff=60, max_retries=5)
def finalize_repo(project_id: str) -> str:
    """After closing: revoke the team, then give the repo to the client (or archive training repos)."""
    if not github.enabled():
        return "github disabled"
    project = Project.objects.select_related("organization").get(pk=project_id)
    if not project.github_repo or project.ownership_transferred_at:
        return "nothing to do"
    sync_access(project_id)
    if project.origin == "platform":
        github.archive(project.github_repo)
        return "archived"
    owner = project.organization.github_account if project.organization else ""
    if not owner:
        return "waiting for client github account"
    project.github_repo = github.transfer(project.github_repo, owner)
    project.ownership_transferred_at = timezone.now()
    project.save(update_fields=["github_repo", "ownership_transferred_at", "updated_at"])
    return "transferred"


# ---------- deadlines (design §7: deadlines.scan) ----------


def _already(kind: str, days: int | None = None, **payload) -> bool:
    from datetime import timedelta

    from apps.notifications.models import Notification

    qs = Notification.objects.filter(kind=kind, **{f"payload__{k}": v for k, v in payload.items()})
    if days is not None:
        qs = qs.filter(created_at__gte=timezone.now() - timedelta(days=days))
    return qs.exists()


def project_deadline(project: Project):
    from datetime import timedelta

    joined = (
        project.assignments.filter(status=AssignmentStatus.ACTIVE)
        .order_by("joined_at")
        .values_list("joined_at", flat=True)
        .first()
    )
    if joined is None:
        return None
    return timezone.localdate(joined) + timedelta(days=project.expected_duration_days), joined


def last_activity(project: Project, since):
    from django.db.models import Max

    from .models import GitHubActivity, Task, TaskComment

    stamps = [
        since,
        GitHubActivity.objects.filter(project=project).aggregate(m=Max("occurred_at"))["m"],
        Task.objects.filter(project=project).aggregate(m=Max("updated_at"))["m"],
        TaskComment.objects.filter(task__project=project).aggregate(m=Max("created_at"))["m"],
    ]
    return max(s for s in stamps if s is not None)


@shared_task
def scan_deadlines() -> dict:
    """Daily: remind 48h before the deadline, warn on the first late day, flag stalled projects."""
    from django.conf import settings

    from apps.notifications import events as ev
    from apps.notifications.services import notify

    from .models import Milestone

    today = timezone.localdate()
    counts = {"reminded": 0, "late": 0, "at_risk": 0, "milestones": 0}
    for project in Project.objects.filter(status__in=["in_progress", "at_risk"]).select_related(
        "reviewer_link__reviewer"
    ):
        found = project_deadline(project)
        if found is None:
            continue
        deadline, started = found
        pid = str(project.pk)
        people = [*ev.team_users(project), ev.reviewer_user(project)]
        days_left = (deadline - today).days

        if 0 < days_left <= 2 and not _already("deadline_soon", project=pid):
            notify(
                people,
                "deadline_soon",
                f"باقي {days_left} يوم على تسليم «{project.title}»",
                f"الموعد: {deadline.isoformat()}.",
                ev.work_url(project),
                project=pid,
            )
            counts["reminded"] += 1
        if days_left < 0 and not _already("deadline_passed", project=pid):
            notify(
                people,
                "deadline_passed",
                f"«{project.title}» تأخر عن موعده",
                "إذا اكو سبب، كتبوه للمشرف بالتشات.",
                ev.work_url(project),
                project=pid,
            )
            counts["late"] += 1

        for m in Milestone.objects.filter(
            project=project, status__in=["pending", "in_progress"], due_date__lt=today
        ):
            if not _already("milestone_overdue", milestone=str(m.pk)):
                notify(
                    people,
                    "milestone_overdue",
                    f"المرحلة «{m.title}» فات موعدها",
                    "",
                    ev.work_url(project),
                    project=pid,
                    milestone=str(m.pk),
                )
                counts["milestones"] += 1

        if project.status != "in_progress" or _already("project_at_risk", days=3, project=pid):
            continue  # a supervisor who just resumed it gets a few quiet days
        late = -days_left
        silent = (timezone.now() - last_activity(project, started)).days
        reason = ""
        if late >= settings.AT_RISK_DAYS_LATE:
            reason = f"متأخر {late} أيام عن الموعد."
        elif silent >= settings.AT_RISK_DAYS_SILENT:
            reason = f"ماكو أي نشاط من {silent} أيام."
        if reason:
            project.transition("at_risk", reason=reason)
            counts["at_risk"] += 1
    return counts
