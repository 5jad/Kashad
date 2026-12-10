from django.dispatch import receiver

from apps.core.state_machine import status_changed
from apps.execution.models import Task


@receiver(status_changed, sender=Task)
def task_submitted(sender, instance: Task, to_status: str, **kwargs):
    if to_status == "in_review" and instance.pr_url:
        from .services import queue_pre_review

        queue_pre_review(instance)
