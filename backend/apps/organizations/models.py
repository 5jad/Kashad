from django.conf import settings
from django.db import models

from apps.core.models import BaseModel


class OrgKind(models.TextChoices):
    INDIVIDUAL = "individual", "فرد"
    COMPANY = "company", "شركة"


class Organization(BaseModel):
    """The client side of the platform: an individual or a company that posts projects and hires."""

    kind = models.CharField(max_length=20, choices=OrgKind)
    name = models.CharField(max_length=150)
    website = models.URLField(blank=True)
    sector = models.CharField(max_length=100, blank=True)
    description = models.TextField(max_length=2000, blank=True)
    city = models.CharField(max_length=100, blank=True)
    # GitHub user or org that receives finished project repositories.
    github_account = models.CharField(max_length=39, blank=True)
    verified_at = models.DateTimeField(null=True, blank=True)
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name

    @property
    def verified(self) -> bool:
        return self.verified_at is not None


class MemberRole(models.TextChoices):
    OWNER = "owner", "مالك"
    MEMBER = "member", "عضو"


class OrganizationMember(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="memberships")
    role = models.CharField(max_length=10, choices=MemberRole, default=MemberRole.MEMBER)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "user"], name="org_member_unique")]

    def __str__(self) -> str:
        return f"{self.user} @ {self.organization} ({self.role})"
