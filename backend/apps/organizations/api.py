from typing import Literal
from uuid import UUID

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from ninja import Router, Schema, Status
from pydantic import EmailStr, Field, HttpUrl

from apps.accounts.models import User
from apps.accounts.permissions import RoleAuth, admin_only
from apps.core.audit import audit
from apps.core.errors import ApiError

from .models import MemberRole, Organization, OrganizationMember, OrgKind

router = Router(tags=["organizations"])
admin_router = Router(tags=["admin: organizations"], auth=admin_only)
client_only = RoleAuth("client")


class OrganizationOut(Schema):
    id: UUID
    kind: str
    name: str
    website: str
    sector: str
    description: str
    city: str
    github_account: str
    verified: bool
    my_role: str | None = None


class OrganizationIn(Schema):
    kind: Literal["individual", "company"]
    name: str = Field(min_length=2, max_length=150)
    website: HttpUrl | None = None
    sector: str = Field(default="", max_length=100)
    description: str = Field(default="", max_length=2000)
    city: str = Field(default="", max_length=100)


class OrganizationUpdateIn(Schema):
    kind: Literal["individual", "company"] | None = None
    github_account: str | None = Field(
        default=None, max_length=39, pattern=r"^$|^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$"
    )
    name: str | None = Field(default=None, min_length=2, max_length=150)
    website: HttpUrl | None = None
    sector: str | None = Field(default=None, max_length=100)
    description: str | None = Field(default=None, max_length=2000)
    city: str | None = Field(default=None, max_length=100)


class MemberOut(Schema):
    user_id: UUID
    full_name: str
    email: str
    role: str

    @staticmethod
    def resolve_user_id(obj) -> UUID:
        return obj.user_id

    @staticmethod
    def resolve_full_name(obj) -> str:
        return obj.user.full_name

    @staticmethod
    def resolve_email(obj) -> str:
        return obj.user.email


class AddMemberIn(Schema):
    email: EmailStr
    role: Literal["owner", "member"] = "member"


def _out(org: Organization, role: str | None) -> dict:
    return {
        "id": org.id,
        "kind": org.kind,
        "name": org.name,
        "website": org.website,
        "sector": org.sector,
        "description": org.description,
        "city": org.city,
        "github_account": org.github_account,
        "verified": org.verified,
        "my_role": role,
    }


def _membership(user, org_id) -> OrganizationMember:
    m = (
        OrganizationMember.objects.select_related("organization")
        .filter(user=user, organization_id=org_id)
        .first()
    )
    if m is None:  # same answer whether the org exists or not
        raise ApiError(404, "not_found", "المنظمة غير موجودة.")
    return m


def _require_owner(m: OrganizationMember) -> None:
    if m.role != MemberRole.OWNER:
        raise ApiError(403, "forbidden", "هذا الإجراء لمالك المنظمة فقط.")


@router.get("/me/organizations", response=list[OrganizationOut], auth=client_only)
def my_organizations(request):
    ms = OrganizationMember.objects.select_related("organization").filter(user=request.auth)
    return [_out(m.organization, m.role) for m in ms]


@router.post("/organizations", response={201: OrganizationOut}, auth=client_only)
def create_organization(request, payload: OrganizationIn):
    if OrganizationMember.objects.filter(user=request.auth, role=MemberRole.OWNER).count() >= 5:
        raise ApiError(400, "limit_reached", "وصلت الحد الأقصى للمنظمات.")
    data = payload.dict()
    data["website"] = str(data["website"]) if data["website"] else ""
    with transaction.atomic():
        org = Organization.objects.create(**data)
        OrganizationMember.objects.create(organization=org, user=request.auth, role=MemberRole.OWNER)
    audit("org.created", actor=request.auth, target=org, request=request)
    return Status(201, _out(org, MemberRole.OWNER))


@router.get("/organizations/{org_id}", response=OrganizationOut, auth=client_only)
def get_organization(request, org_id: UUID):
    m = _membership(request.auth, org_id)
    return _out(m.organization, m.role)


@router.patch("/organizations/{org_id}", response=OrganizationOut, auth=client_only)
def update_organization(request, org_id: UUID, payload: OrganizationUpdateIn):
    m = _membership(request.auth, org_id)
    _require_owner(m)
    org = m.organization
    changes = payload.dict(exclude_unset=True, exclude_none=True)
    if "website" in changes:
        changes["website"] = str(changes["website"])
    # A verified company that changes its legal identity has to be verified again.
    if org.verified and ({"name", "kind"} & changes.keys()):
        org.verified_at, org.verified_by = None, None
    for field, value in changes.items():
        setattr(org, field, value)
    org.save()
    return _out(org, m.role)


@router.get("/organizations/{org_id}/members", response=list[MemberOut], auth=client_only)
def list_members(request, org_id: UUID):
    _membership(request.auth, org_id)
    return (
        OrganizationMember.objects.select_related("user")
        .filter(organization_id=org_id)
        .order_by("created_at")
    )


@router.post("/organizations/{org_id}/members", response={201: MemberOut}, auth=client_only)
def add_member(request, org_id: UUID, payload: AddMemberIn):
    m = _membership(request.auth, org_id)
    _require_owner(m)
    if m.organization.kind == OrgKind.INDIVIDUAL:
        raise ApiError(400, "individual_org", "الحساب الفردي ما يقبل أعضاء. حوّله لشركة أول.")
    user = User.objects.filter(email__iexact=payload.email, is_active=True).first()
    if user is None:
        # Invitations by email come with the notifications sprint.
        raise ApiError(404, "user_not_found", "ماكو حساب بهذا الإيميل. خليه يسجل أول.")
    member, created = OrganizationMember.objects.get_or_create(
        organization=m.organization, user=user, defaults={"role": payload.role}
    )
    if not created:
        raise ApiError(409, "already_member", "هذا المستخدم عضو أصلاً.")
    if not user.is_client:
        user.grant_role("client")
        user.save(update_fields=["is_client", "updated_at"])
    audit(
        "org.member_added",
        actor=request.auth,
        target=m.organization,
        data={"user": str(user.pk), "role": payload.role},
        request=request,
    )
    return Status(201, member)


@router.delete("/organizations/{org_id}/members/{user_id}", response={204: None}, auth=client_only)
def remove_member(request, org_id: UUID, user_id: UUID):
    m = _membership(request.auth, org_id)
    if str(user_id) != str(request.auth.pk):  # anyone may leave; removing others needs ownership
        _require_owner(m)
    target = get_object_or_404(OrganizationMember, organization_id=org_id, user_id=user_id)
    if (
        target.role == MemberRole.OWNER
        and not OrganizationMember.objects.filter(organization_id=org_id, role=MemberRole.OWNER)
        .exclude(pk=target.pk)
        .exists()
    ):
        raise ApiError(400, "last_owner", "لازم يبقى مالك واحد على الأقل.")
    target.delete()
    audit(
        "org.member_removed",
        actor=request.auth,
        target=m.organization,
        data={"user": str(user_id)},
        request=request,
    )
    return Status(204, None)


class VerifyIn(Schema):
    verified: bool


@admin_router.get("/organizations", response=list[OrganizationOut])
def admin_list_organizations(request, unverified: bool = False, kind: str | None = None):
    qs = Organization.objects.order_by("-created_at")
    if unverified:
        qs = qs.filter(verified_at__isnull=True)
    if kind:
        qs = qs.filter(kind=kind)
    return [_out(o, None) for o in qs[:200]]


@admin_router.patch("/organizations/{org_id}/verification", response=OrganizationOut)
def admin_verify(request, org_id: UUID, payload: VerifyIn):
    org = get_object_or_404(Organization, pk=org_id)
    if payload.verified:
        org.verified_at, org.verified_by = timezone.now(), request.auth
    else:
        org.verified_at, org.verified_by = None, None
    org.save(update_fields=["verified_at", "verified_by", "updated_at"])
    audit(
        "admin.org_verification",
        actor=request.auth,
        target=org,
        data={"verified": payload.verified},
        request=request,
    )
    return _out(org, None)
