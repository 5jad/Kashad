from datetime import date, datetime
from uuid import UUID

from django.shortcuts import get_object_or_404
from ninja import Router, Schema
from pydantic import Field

from apps.accounts.models import User
from apps.accounts.permissions import RoleAuth, admin_only

from . import metrics, services
from .models import MetricsSnapshot, ReviewAudit, ReviewerStats

admin_router = Router(tags=["admin: quality"], auth=admin_only)
reviewer_router = Router(tags=["review: quality"], auth=RoleAuth("reviewer", "admin"))


class AuditOut(Schema):
    id: UUID
    selected_reason: str
    reviewer_name: str
    project_id: UUID
    project_title: str
    target_kind: str
    target_title: str
    task_id: UUID | None
    pr_url: str
    review_comments: str
    review_rating: int | None
    reviewed_at: datetime
    agrees: bool | None
    notes: str
    auditor_name: str | None
    decided_at: datetime | None


class AuditDecisionIn(Schema):
    agrees: bool
    notes: str = Field(default="", max_length=3000)


class StatsOut(Schema):
    reviewer_id: UUID
    reviewer_name: str
    approvals_count: int
    audited_count: int
    audit_agree_rate: float | None
    disputes_lost: int
    avg_client_rating: float | None
    quality_score: float | None
    under_watch: bool
    audit_rate: float


class MyStatsOut(StatsOut):
    threshold: float
    recover_at: float
    recent_audits: list[AuditOut]


def _audit_out(a: ReviewAudit) -> dict:
    r = a.review
    if r.task_id:
        title = f"تاسك #{r.task.number}: {r.task.title}"
    elif r.milestone_id:
        title = f"مرحلة: {r.milestone.title}"
    else:
        title = "التسليم النهائي"
    return {
        "id": a.pk,
        "selected_reason": a.selected_reason,
        "reviewer_name": r.reviewer.full_name,
        "project_id": r.project_id,
        "project_title": r.project.title,
        "target_kind": r.target_kind,
        "target_title": title,
        "task_id": r.task_id,
        "pr_url": r.task.pr_url if r.task_id else "",
        "review_comments": r.comments,
        "review_rating": r.rating,
        "reviewed_at": r.created_at,
        "agrees": a.agrees,
        "notes": a.notes,
        "auditor_name": a.auditor.full_name if a.auditor else None,
        "decided_at": a.decided_at,
    }


def _stats_out(s: ReviewerStats) -> dict:
    return {
        "reviewer_id": s.reviewer_id,
        "reviewer_name": s.reviewer.full_name,
        "approvals_count": s.approvals_count,
        "audited_count": s.audited_count,
        "audit_agree_rate": s.audit_agree_rate,
        "disputes_lost": s.disputes_lost,
        "avg_client_rating": round(s.avg_client_rating, 2) if s.avg_client_rating is not None else None,
        "quality_score": s.quality_score,
        "under_watch": s.suspended_at is not None,
        "audit_rate": services.audit_rate(s),
    }


AUDIT_QS = ReviewAudit.objects.select_related(
    "review__reviewer", "review__project", "review__task", "review__milestone", "auditor"
)


@admin_router.get("/audits", response=list[AuditOut])
def audit_queue(request, done: bool = False):
    qs = AUDIT_QS.filter(decided_at__isnull=not done)
    if done:
        qs = qs.order_by("-decided_at")
    return [_audit_out(a) for a in qs[:100]]


@admin_router.post("/audits/{audit_id}", response=AuditOut)
def audit_decide(request, audit_id: UUID, payload: AuditDecisionIn):
    a = get_object_or_404(ReviewAudit, pk=audit_id)
    services.decide(a, request.user, agrees=payload.agrees, notes=payload.notes, request=request)
    return _audit_out(AUDIT_QS.get(pk=audit_id))


@admin_router.get("/reviewers/quality", response=list[StatsOut])
def reviewers_quality(request):
    for u in User.objects.filter(is_reviewer=True, review_stats__isnull=True):
        services.stats_for(u)
    qs = ReviewerStats.objects.select_related("reviewer").filter(reviewer__is_reviewer=True)
    return sorted(
        (_stats_out(s) for s in qs), key=lambda s: (s["quality_score"] is None, s["quality_score"] or 0)
    )


class HistoryPoint(Schema):
    day: date
    data: dict


class MetricsOut(Schema):
    now: dict
    history: list[HistoryPoint]


@admin_router.get("/metrics", response=MetricsOut)
def admin_metrics(request):
    return {"now": metrics.compute(), "history": list(MetricsSnapshot.objects.all()[:30])}


@reviewer_router.get("/me/reviewer-stats", response=MyStatsOut)
def my_reviewer_stats(request):
    stats = services.recompute(request.user)
    recent = AUDIT_QS.filter(review__reviewer=request.user, decided_at__isnull=False).order_by("-decided_at")[
        :20
    ]
    return {
        **_stats_out(stats),
        "threshold": services._threshold("REVIEWER_QUALITY_MIN", 70),
        "recover_at": services._threshold("REVIEWER_QUALITY_RECOVER", 75),
        "recent_audits": [_audit_out(a) for a in recent],
    }
