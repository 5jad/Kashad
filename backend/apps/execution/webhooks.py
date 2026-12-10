"""GitHub webhook → activity feed. Only signed deliveries for repositories we created are stored."""

import re
from datetime import datetime

from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.projects.models import Project

from .models import ActivityKind, GitHubActivity, Task

TASK_BRANCH = re.compile(r"^task/(\d+)(?:-|$)", re.IGNORECASE)
TASK_TITLE = re.compile(r"\btask[-#\s]?(\d+)\b", re.IGNORECASE)
MAX_COMMITS = 20


def _when(value) -> datetime:
    parsed = parse_datetime(value) if isinstance(value, str) else None
    return parsed or timezone.now()


def _task_for(project: Project, branch: str = "", title: str = "") -> Task | None:
    m = TASK_BRANCH.match(branch or "") or TASK_TITLE.search(title or "")
    if not m:
        return None
    return project.tasks.filter(number=int(m.group(1))).first()


def handle(event: str, delivery_id: str, payload: dict) -> int:
    """Store the event. Returns the number of activity rows written."""
    repo = (payload.get("repository") or {}).get("full_name", "")
    if not repo:
        return 0
    project = Project.objects.filter(github_repo__iexact=repo).first()
    if project is None:
        return 0

    rows: list[GitHubActivity] = []
    if event == "push":
        branch = (payload.get("ref") or "").removeprefix("refs/heads/")
        task = _task_for(project, branch)
        for c in (payload.get("commits") or [])[:MAX_COMMITS]:
            message = (c.get("message") or "").splitlines()[0] if c.get("message") else ""
            rows.append(
                GitHubActivity(
                    project=project,
                    task=task or _task_for(project, title=message),
                    delivery_id=delivery_id,
                    kind=ActivityKind.PUSH,
                    actor_github=((c.get("author") or {}).get("username") or "")[:40],
                    title=message[:300],
                    url=(c.get("url") or "")[:500],
                    sha=(c.get("id") or "")[:40],
                    branch=branch[:200],
                    occurred_at=_when(c.get("timestamp")),
                )
            )
    elif event in {"pull_request", "pull_request_review"}:
        pr = payload.get("pull_request") or {}
        branch = ((pr.get("head") or {}).get("ref") or "")[:200]
        task = _task_for(project, branch, pr.get("title") or "")
        if event == "pull_request":
            kind, actor, url = (
                ActivityKind.PULL_REQUEST,
                (pr.get("user") or {}).get("login"),
                pr.get("html_url"),
            )
            when = pr.get("updated_at")
            if task and payload.get("action") == "opened" and not task.pr_url and pr.get("html_url"):
                task.pr_url = pr["html_url"][:200]
                task.save(update_fields=["pr_url", "updated_at"])
        else:
            review = payload.get("review") or {}
            kind, actor, url = (
                ActivityKind.REVIEW,
                (review.get("user") or {}).get("login"),
                review.get("html_url"),
            )
            when = review.get("submitted_at")
        rows.append(
            GitHubActivity(
                project=project,
                task=task,
                delivery_id=delivery_id,
                kind=kind,
                action=(payload.get("action") or "")[:30],
                actor_github=(actor or "")[:40],
                title=(pr.get("title") or "")[:300],
                url=(url or "")[:500],
                sha=((pr.get("head") or {}).get("sha") or "")[:40],
                pr_number=pr.get("number"),
                branch=branch,
                occurred_at=_when(when),
            )
        )
    if not rows:
        return 0
    before = project.github_activity.count()
    GitHubActivity.objects.bulk_create(rows, ignore_conflicts=True)  # redelivered events are skipped
    return project.github_activity.count() - before
