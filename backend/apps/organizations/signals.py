from django.conf import settings
from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import MemberRole, OrganizationMember, OrgKind


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def ensure_personal_organization(sender, instance, **kwargs):
    """A client must belong to at least one organization to post projects.

    Give new clients a personal ("individual") one; they can add a company later.
    """
    if not instance.is_client or OrganizationMember.objects.filter(user=instance).exists():
        return
    from .models import Organization

    with transaction.atomic():
        org = Organization.objects.create(kind=OrgKind.INDIVIDUAL, name=instance.full_name)
        OrganizationMember.objects.create(organization=org, user=instance, role=MemberRole.OWNER)
