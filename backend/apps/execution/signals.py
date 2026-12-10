from django.db import transaction
from django.dispatch import receiver

from apps.core.state_machine import status_changed
from apps.projects.models import Project

from . import github


@receiver(status_changed, sender=Project)
def project_status_changed(sender, instance: Project, to_status: str, **kwargs):
    if not github.enabled():
        return
    from .tasks import setup_repo, sync_access

    if to_status == "in_progress" and not instance.github_repo:
        transaction.on_commit(lambda: setup_repo.delay(str(instance.pk)))
    elif to_status == "cancelled":
        # Programmers lose write access as soon as the work stops; closed projects are handled
        # by finalize_repo (revoke, then hand over or archive).
        transaction.on_commit(lambda: sync_access.delay(str(instance.pk)))
