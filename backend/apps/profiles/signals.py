from django.conf import settings
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import ProgrammerProfile


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def ensure_programmer_profile(sender, instance, **kwargs):
    """Every account with the programmer role has exactly one profile."""
    if instance.is_programmer:
        ProgrammerProfile.objects.get_or_create(user=instance)
