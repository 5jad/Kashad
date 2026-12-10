"""Who hears about what. Services call these; project status changes come through signals."""

from django.contrib.auth import get_user_model

from .services import notify


def team_users(project) -> list:
    from apps.projects.models import AssignmentStatus

    return [
        a.programmer.user
        for a in project.assignments.select_related("programmer__user").filter(
            status__in=[AssignmentStatus.ACTIVE, AssignmentStatus.COMPLETED]
        )
    ]


def client_users(project) -> list:
    if not project.organization_id:
        return []
    return [m.user for m in project.organization.memberships.select_related("user")]


def reviewer_user(project):
    link = getattr(project, "reviewer_link", None)
    return link.reviewer if link else None


def admins() -> list:
    return list(get_user_model().objects.filter(is_staff=True, is_active=True))


def work_url(project) -> str:
    return f"/work/{project.pk}"


# ---------- applications ----------


def application_accepted(app) -> None:
    notify(
        [app.programmer.user],
        "application_accepted",
        f"انقبلت بمشروع «{app.project.title}»",
        f"انختارت لمقعد «{app.seat.role_title}». افتح مساحة العمل وشوف المراحل والتاسكات.",
        work_url(app.project),
        project=str(app.project_id),
    )


def application_rejected(app) -> None:
    notify(
        [app.programmer.user],
        "application_rejected",
        f"ما انقبل تقديمك على «{app.project.title}»",
        "لا تزعل، اكو مشاريع ثانية مفتوحة.",
        "/projects",
        project=str(app.project_id),
    )


# ---------- tasks & milestones ----------


def task_assigned(task, users) -> None:
    notify(
        users,
        "task_assigned",
        f"تاسك جديد إلك: #{task.number} {task.title}",
        "",
        f"/tasks/{task.pk}",
        project=str(task.project_id),
    )


def task_submitted(task) -> None:
    notify(
        [reviewer_user(task.project)],
        "task_submitted",
        f"تاسك بانتظار مراجعتك: #{task.number} {task.title}",
        f"مشروع «{task.project.title}».",
        f"/tasks/{task.pk}",
        project=str(task.project_id),
    )


def task_reviewed(task, approved: bool) -> None:
    title = f"انعتمد التاسك #{task.number} ✓" if approved else f"التاسك #{task.number} يحتاج تعديل"
    notify(
        [p.user for p in task.assignees.select_related("user")],
        "task_reviewed",
        title,
        task.title,
        f"/tasks/{task.pk}",
        project=str(task.project_id),
    )


def milestone_reviewed(m, approved: bool) -> None:
    title = f"انعتمدت المرحلة «{m.title}» ✓" if approved else f"المرحلة «{m.title}» تحتاج تعديل"
    notify(
        team_users(m.project), "milestone_reviewed", title, "", work_url(m.project), project=str(m.project_id)
    )


# ---------- team changes ----------

LEAVE_TEXT = {
    "withdrew": "انسحب من المشروع",
    "inactive": "انشال من المقعد لانقطاعه عن الشغل",
    "removed": "انشال من المقعد بقرار المشرف",
}


def member_left(assignment, penalty: int) -> None:
    project = assignment.project
    name = assignment.programmer.user.full_name
    others = [u for u in team_users(project) if u.pk != assignment.programmer.user_id]
    seat = assignment.seat.role_title
    text = LEAVE_TEXT.get(assignment.leave_reason, "طلع من المشروع")
    notify(
        [*others, reviewer_user(project)],
        "member_left",
        f"{name} {text}",
        f"مقعد «{seat}» صار شاغر بمشروع «{project.title}». تاسكاته غير المنجزة رجعت للوحة.",
        work_url(project),
        project=str(project.pk),
    )
    body = f"انخصمت {penalty} نقطة." if penalty else ""
    notify(
        [assignment.programmer.user],
        "member_left",
        f"طلعت من مشروع «{project.title}»",
        body,
        "/me/progress",
        project=str(project.pk),
    )


def backup_joined(assignment) -> None:
    project = assignment.project
    name = assignment.programmer.user.full_name
    notify(
        [assignment.programmer.user],
        "application_accepted",
        f"انختارت احتياط بمشروع «{project.title}»",
        f"مقعد «{assignment.seat.role_title}». الشغل ماشي؛ شوف اللوحة والتاسكات المفتوحة.",
        work_url(project),
        project=str(project.pk),
    )
    others = [u for u in team_users(project) if u.pk != assignment.programmer.user_id]
    notify(
        others,
        "backup_joined",
        f"{name} انضم للفريق",
        f"مكان مقعد «{assignment.seat.role_title}».",
        work_url(project),
        project=str(project.pk),
    )
