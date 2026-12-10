import logging

from django.dispatch import receiver

from apps.core.state_machine import status_changed
from apps.projects.models import Project, ProjectStatus

from . import services

log = logging.getLogger(__name__)


@receiver(status_changed, sender=Project)
def on_project_closed(sender, instance: Project, to_status: str, **kwargs) -> None:
    if to_status != ProjectStatus.CLOSED:
        return
    try:
        services.settle_on_close(instance)
    except Exception:  # never lose the close; the admin page shows unsettled escrow to retry
        log.exception("settling project %s failed", instance.pk)
