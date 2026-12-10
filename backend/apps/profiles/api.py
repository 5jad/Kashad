from django.db import transaction
from django.db.models import Prefetch
from ninja import Router

from apps.accounts.permissions import RoleAuth
from apps.catalog.models import Technology
from apps.core.errors import ApiError

from .models import RESERVED_SLUGS, ProgrammerProfile, ProgrammerSkill, ProgrammerStatus, SkillSource
from .schemas import MyProfileOut, MyProfileUpdateIn, PublicProfileOut, SkillsIn

router = Router(tags=["profiles"])
programmer_only = RoleAuth("programmer")


def my_profile(user) -> ProgrammerProfile:
    profile, _ = ProgrammerProfile.objects.get_or_create(user=user)
    return profile


@router.get("/me/programmer-profile", response=MyProfileOut, auth=programmer_only)
def get_my_profile(request):
    return my_profile(request.auth)


@router.patch("/me/programmer-profile", response=MyProfileOut, auth=programmer_only)
def update_my_profile(request, payload: MyProfileUpdateIn):
    profile = my_profile(request.auth)
    changes = payload.dict(exclude_unset=True, exclude_none=True)
    slug = changes.get("public_slug")
    if slug and slug != profile.public_slug:
        if slug in RESERVED_SLUGS:
            raise ApiError(409, "slug_taken", "هذا الرابط محجوز.")
        if ProgrammerProfile.objects.filter(public_slug=slug).exclude(pk=profile.pk).exists():
            raise ApiError(409, "slug_taken", "هذا الرابط مستخدم.")
    if "github_username" in changes:
        changes["github_username"] = changes["github_username"].strip().lstrip("@")
    for field, value in changes.items():
        setattr(profile, field, value)
    profile.full_clean(exclude=["user"])
    profile.save()
    return profile


@router.put("/me/skills", response=MyProfileOut, auth=programmer_only)
def set_declared_skills(request, payload: SkillsIn):
    """Replaces the self-declared skills. Verified skills (assessment, projects) are untouched."""
    profile = my_profile(request.auth)
    slugs = list(dict.fromkeys(payload.technologies))
    techs = list(Technology.objects.filter(slug__in=slugs, is_active=True))
    if missing := sorted(set(slugs) - {t.slug for t in techs}):
        raise ApiError(422, "unknown_technology", "تقنية غير معروفة.", {"technologies": missing})
    with transaction.atomic():
        profile.skills.filter(source=SkillSource.SELF).delete()
        ProgrammerSkill.objects.bulk_create(
            ProgrammerSkill(programmer=profile, technology=t, source=SkillSource.SELF) for t in techs
        )
    return profile


@router.get("/programmers/{slug}", response=PublicProfileOut, auth=None)
def public_profile(request, slug: str):
    profile = (
        ProgrammerProfile.objects.select_related("user")
        .prefetch_related(
            Prefetch(
                "skills",
                queryset=ProgrammerSkill.objects.select_related("technology").order_by("-score"),
            ),
            "certificates",
        )
        .filter(public_slug=slug, is_public=True, user__is_active=True)
        .exclude(status=ProgrammerStatus.SUSPENDED)
        .first()
    )
    if profile is None:
        raise ApiError(404, "not_found", "البروفايل غير موجود.")
    return profile
