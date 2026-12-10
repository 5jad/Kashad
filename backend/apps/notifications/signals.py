from django.dispatch import receiver

from apps.core.state_machine import status_changed
from apps.projects.models import Project

from . import events as ev
from .services import notify

DECISIONS = {
    "open": ("انقبل مشروعك وانتشر", "المبرمجين يكدرون يقدمون عليه هسه."),
    "awaiting_deposit": ("انقبل مشروعك", "يبقى الإيداع حتى ينتشر."),
    "changes_requested": ("مشروعك يحتاج تعديل", "الإدارة كتبت ملاحظات. عدّل وارجع أرسله."),
    "rejected": ("ما انقبل مشروعك", "شوف ملاحظات الإدارة بصفحة المشروع."),
}


@receiver(status_changed, sender=Project)
def project_status(sender, instance: Project, from_status: str, to_status: str, **kwargs):
    p = instance
    title = p.title
    client_url = f"/client/projects/{p.pk}"
    work = ev.work_url(p)

    if from_status == "pending_review" and to_status in DECISIONS:
        head, body = DECISIONS[to_status]
        notify(
            ev.client_users(p), "project_decision", f"{head}: «{title}»", body, client_url, project=str(p.pk)
        )
    elif to_status == "in_progress" and from_status == "selecting":
        notify(
            [*ev.client_users(p), ev.reviewer_user(p)],
            "project_started",
            f"بدأ تنفيذ «{title}»",
            "الفريق اكتمل والشغل بدأ.",
            work,
            project=str(p.pk),
        )
    elif to_status == "at_risk":
        notify(
            [ev.reviewer_user(p), *ev.admins()],
            "project_at_risk",
            f"مشروع متعثر: «{title}»",
            kwargs.get("reason", "") or "المشروع متأخر أو ماكو شغل عليه من أيام.",
            work,
            project=str(p.pk),
        )
        notify(
            ev.team_users(p),
            "project_at_risk_team",
            f"«{title}» صار متعثر",
            "المشرف راح يتواصل وياكم. إذا اكو مشكلة كتبوها بالتشات.",
            work,
            project=str(p.pk),
        )
    elif to_status == "delivered" and p.origin == "client":
        notify(
            ev.client_users(p),
            "project_delivered",
            f"انسلّم مشروعك «{title}»",
            "راجع الشغل واستلمه وقيّم الفريق. إذا ما رديت خلال أسبوع يُعتبر مستلَم.",
            work,
            project=str(p.pk),
        )
    elif to_status == "warranty":
        notify(
            ev.team_users(p),
            "project_accepted",
            f"العميل استلم «{title}»",
            "بدت فترة الضمان. صلّحوا أي خلل يطلع لغاية نهايتها.",
            work,
            project=str(p.pk),
        )
    elif to_status == "closed":
        notify(
            ev.team_users(p),
            "certificate_issued",
            f"مبروك! طلعت شهادتك لمشروع «{title}»",
            "نقاطك انضافت وشهادتك جاهزة للطباعة والمشاركة.",
            "/me/progress",
            project=str(p.pk),
        )
    elif to_status == "cancelled":
        notify(
            [*ev.team_users(p), *ev.client_users(p)],
            "project_cancelled",
            f"انلغى مشروع «{title}»",
            "",
            "/dashboard",
            project=str(p.pk),
        )
