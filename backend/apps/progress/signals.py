from django.dispatch import receiver

from apps.core.state_machine import status_changed
from apps.projects.models import Origin, Project


@receiver(status_changed, sender=Project)
def close_training_on_delivery(sender, instance: Project, to_status: str, **kwargs):
    if to_status == "delivered" and instance.origin == Origin.PLATFORM:
        from .services import close_training

        close_training(instance)
