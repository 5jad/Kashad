from django.db.models.signals import post_save
from django.dispatch import receiver

from apps.execution.models import Review
from apps.progress.models import Rating

from . import services


@receiver(post_save, sender=Review)
def sample_approvals(sender, instance: Review, created: bool, **kwargs):
    if created:
        services.maybe_sample(instance)


@receiver(post_save, sender=Rating)
def client_rating_changes_score(sender, instance: Rating, created: bool, **kwargs):
    link = getattr(instance.project, "reviewer_link", None)
    if created and link and instance.direction == "client_to_programmer":
        services.recompute(link.reviewer)
