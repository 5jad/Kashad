"""Admin metrics (report §10.2), computed from records only — never typed in by hand."""

from datetime import timedelta

from django.db.models import Avg, Count, Min, Q, Sum
from django.utils import timezone

from apps.disputes.models import Dispute
from apps.execution.models import Review, ReviewTarget, Task
from apps.organizations.models import Organization
from apps.profiles.models import ProgrammerProfile
from apps.progress.models import Certificate, Rating, RatingDirection
from apps.projects.models import Application, Assignment, Project

from .models import MetricsSnapshot, ReviewAudit


def _rate(part: int, whole: int) -> float | None:
    return round(part / whole, 3) if whole else None


def compute() -> dict:
    projects = Project.objects.all()
    delivered = projects.filter(delivered_at__isnull=False)
    delivered_ids = list(delivered.values_list("pk", flat=True))

    # Client satisfaction: one score per project (the team's ratings are averaged), positive = 4+.
    per_project = (
        Rating.objects.filter(direction=RatingDirection.CLIENT_TO_PROGRAMMER)
        .values("project_id")
        .annotate(q=Avg("quality"))
    )
    rated = len(per_project)
    positive = sum(1 for r in per_project if r["q"] >= 4)

    orgs = (
        Organization.objects.annotate(done=Count("projects", filter=Q(projects__delivered_at__isnull=False)))
        .filter(done__gte=1)
        .values_list("done", flat=True)
    )
    orgs = list(orgs)

    changed = set(
        Review.objects.filter(
            target_kind=ReviewTarget.MILESTONE,
            decision=Review.Decision.CHANGES_REQUESTED,
            project_id__in=delivered_ids,
        ).values_list("project_id", flat=True)
    )

    starts = dict(
        Assignment.objects.filter(project_id__in=delivered_ids)
        .values("project_id")
        .annotate(s=Min("joined_at"))
        .values_list("project_id", "s")
    )
    on_time = 0
    for p in delivered.only("pk", "delivered_at", "expected_duration_days"):
        start = starts.get(p.pk)
        if start and timezone.localdate(p.delivered_at) <= timezone.localdate(start) + timedelta(
            days=p.expected_duration_days
        ):
            on_time += 1

    programmers = ProgrammerProfile.objects.all()
    approvals = Review.objects.filter(decision=Review.Decision.APPROVED).count()
    audits = ReviewAudit.objects.all()
    disputes = Dispute.objects.all()

    return {
        "generated_at": timezone.now().isoformat(),
        "projects": {
            "total": projects.count(),
            "by_status": dict(projects.values_list("status").annotate(n=Count("id")).order_by()),
            "delivered": len(delivered_ids),
            "closed": projects.filter(status="closed").count(),
        },
        "clients": {
            "rated_projects": rated,
            "positive_rate": _rate(positive, rated),
            "with_delivered_project": len(orgs),
            "repeat_rate": _rate(sum(1 for n in orgs if n >= 2), len(orgs)),
        },
        "execution": {
            "first_pass_rate": _rate(len(delivered_ids) - len(changed), len(delivered_ids)),
            "avg_review_rounds": round(
                Task.objects.filter(status="done").aggregate(a=Avg("review_round"))["a"] or 0, 2
            ),
            "on_time_rate": _rate(on_time, len(delivered_ids)),
        },
        "programmers": {
            "registered": programmers.count(),
            "active": programmers.filter(status="active").count(),
            "applied": Application.objects.values("programmer").distinct().count(),
            "selected": Assignment.objects.values("programmer").distinct().count(),
            "certified": Certificate.objects.filter(revoked_at__isnull=True)
            .values("programmer")
            .distinct()
            .count(),
            "by_level": dict(programmers.values_list("level").annotate(n=Count("id")).order_by()),
        },
        "reviews": {
            "approvals": approvals,
            "audited": audits.filter(decided_at__isnull=False).count(),
            "pending_audits": audits.filter(decided_at__isnull=True).count(),
            "sample_rate": _rate(audits.count(), approvals),
            "agree_rate": _rate(
                audits.filter(agrees=True).count(), audits.filter(decided_at__isnull=False).count()
            ),
        },
        "disputes": {
            "open": disputes.exclude(status="resolved").count(),
            "resolved": disputes.filter(status="resolved").count(),
            "by_against": dict(
                disputes.filter(status="resolved").values_list("against").annotate(n=Count("id")).order_by()
            ),
        },
        "ai": _ai_usage(),
        # Hire conversion and programmer income arrive with the hiring and money phases.
        "hire_conversion": None,
    }


def _ai_usage() -> dict:
    from apps.ai.models import AIUsage

    since = timezone.now() - timedelta(days=30)
    rows = AIUsage.objects.filter(created_at__gte=since)
    by_kind = {
        r["kind"]: {"requests": r["n"], "cost_usd": float(r["c"] or 0)}
        for r in rows.values("kind").annotate(n=Count("id"), c=Sum("cost_usd")).order_by()
    }
    return {
        "requests_30d": rows.count(),
        "failed_30d": rows.filter(ok=False).count(),
        "cost_usd_30d": round(float(rows.aggregate(c=Sum("cost_usd"))["c"] or 0), 4),
        "by_kind": by_kind,
    }


def snapshot() -> MetricsSnapshot:
    data = compute()
    snap, _ = MetricsSnapshot.objects.update_or_create(day=timezone.localdate(), defaults={"data": data})
    return snap
