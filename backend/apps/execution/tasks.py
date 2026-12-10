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
