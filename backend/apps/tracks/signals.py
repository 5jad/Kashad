from django.db import transaction
from django.dispatch import receiver

from apps.core.state_machine import status_changed
from apps.projects.models import Assignment, AssignmentStatus, Project, ProjectStatus

from . import services


@receiver(status_changed, sender=Project)
def on_project_closed(sender, instance: Project, to_status: str, **kwargs) -> None:
    if to_status != ProjectStatus.CLOSED:
        return
    with transaction.atomic():
        for a in Assignment.objects.filter(
            project=instance, status=AssignmentStatus.COMPLETED
        ).select_related("programmer__user"):
            services.refresh_completion(a.programmer)
