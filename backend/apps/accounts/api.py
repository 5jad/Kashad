from django.conf import settings
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404
from ninja import Router, Status
from ninja.pagination import PageNumberPagination, paginate
from ninja.utils import check_csrf

from apps.core import ratelimit
from apps.core.audit import audit, client_ip
from apps.core.errors import ApiError

from . import turnstile
from .models import User
from .permissions import admin_only, authenticated
from .schemas import (
    AddRoleIn,
    AdminRolesIn,
    AdminUserOut,
    CsrfOut,
    LoginIn,
    MeOut,
    MeUpdateIn,
    PasswordChangeIn,
    RegisterIn,
)

router = Router(tags=["auth"])
admin_router = Router(tags=["admin: users"], auth=admin_only)


def _require_csrf(request) -> None:
    # Anonymous endpoints have no auth class to run the CSRF check, so run it here.
    if check_csrf(request) is not None:
        raise ApiError(403, "csrf_failed", "فشل التحقق من CSRF. حدّث الصفحة وحاول مرة ثانية.")


def _password_errors(password: str, user: User | None = None) -> list[str]:
    try:
        validate_password(password, user)
    except DjangoValidationError as exc:
        return list(exc.messages)
    return []


@router.get("/auth/csrf", response=CsrfOut, auth=None)
def csrf(request):
    """Sets the CSRF cookie and returns the token (the frontend sends it as X-CSRFToken)."""
    return {"csrf_token": get_token(request)}


@router.post("/auth/register", response={201: MeOut}, auth=None)
def register(request, payload: RegisterIn):
    _require_csrf(request)
    ip = client_ip(request)
    ratelimit.hit(f"register:{ip}", limit=20, window_seconds=3600)
    if not turnstile.verify(payload.turnstile_token, ip):
        raise ApiError(400, "captcha_failed", "فشل التحقق من أنك إنسان.")

    email = payload.email.lower()
    candidate = User(email=email, full_name=payload.full_name)
    if errors := _password_errors(payload.password, candidate):
        raise ApiError(422, "weak_password", "كلمة المرور ضعيفة.", {"password": errors})
    if User.objects.filter(email__iexact=email).exists():
        raise ApiError(409, "email_taken", "هذا الإيميل مسجل مسبقاً.")

    try:
        with transaction.atomic():
            user = User.objects.create_user(
                email=email,
                password=payload.password,
                full_name=payload.full_name,
                preferred_language=payload.preferred_language,
            )
            user.grant_role(payload.role)
            user.save(update_fields=["is_programmer", "is_client", "updated_at"])
    except IntegrityError:  # lost a race with a parallel registration
        raise ApiError(409, "email_taken", "هذا الإيميل مسجل مسبقاً.") from None

    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    audit("auth.register", actor=user, target=user, data={"role": payload.role}, request=request)
    return Status(201, user)


@router.post("/auth/login", response=MeOut, auth=None)
def login_view(request, payload: LoginIn):
    _require_csrf(request)
    ip = client_ip(request)
    email = payload.email.lower()
    key = f"login:{ip}:{email}"
    ratelimit.hit(key, limit=settings.LOGIN_RATE_LIMIT, window_seconds=settings.LOGIN_RATE_WINDOW_SECONDS)
    if not turnstile.verify(payload.turnstile_token, ip):
        raise ApiError(400, "captcha_failed", "فشل التحقق من أنك إنسان.")

    user = authenticate(request, username=email, password=payload.password)
    if user is None:
        raise ApiError(401, "invalid_credentials", "الإيميل أو كلمة المرور غير صحيحة.")
    ratelimit.reset(key)
    login(request, user)  # rotates the session key
    return user


@router.post("/auth/logout", response={204: None}, auth=authenticated)
def logout_view(request):
    logout(request)
    return Status(204, None)


@router.get("/me", response=MeOut, auth=authenticated)
def me(request):
    return request.auth


@router.patch("/me", response=MeOut, auth=authenticated)
def update_me(request, payload: MeUpdateIn):
    user = request.auth
    changes = payload.dict(exclude_unset=True, exclude_none=True)
    for field, value in changes.items():
        setattr(user, field, value)
    if changes:
        user.save(update_fields=[*changes.keys(), "updated_at"])
    return user


@router.post("/me/password", response={204: None}, auth=authenticated)
def change_password(request, payload: PasswordChangeIn):
    user = request.auth
    if not user.check_password(payload.current_password):
        raise ApiError(400, "wrong_password", "كلمة المرور الحالية غير صحيحة.")
    if errors := _password_errors(payload.new_password, user):
        raise ApiError(422, "weak_password", "كلمة المرور ضعيفة.", {"new_password": errors})
    user.set_password(payload.new_password)
    user.save(update_fields=["password", "updated_at"])
    update_session_auth_hash(request, user)  # keep this session, end the others
    audit("auth.password_changed", actor=user, target=user, request=request)
    return Status(204, None)


@router.post("/me/roles", response=MeOut, auth=authenticated)
def add_role(request, payload: AddRoleIn):
    """Self-service roles only (programmer, client). Reviewer is granted by the administration."""
    user = request.auth
    user.grant_role(payload.role)
    user.save(update_fields=["is_programmer", "is_client", "updated_at"])
    audit("auth.role_added", actor=user, target=user, data={"role": payload.role}, request=request)
    return user


@admin_router.get("/users", response=list[AdminUserOut])
@paginate(PageNumberPagination, page_size=50)
def admin_list_users(request, q: str | None = None, role: str | None = None):
    qs = User.objects.order_by("-created_at")
    if q:
        qs = qs.filter(email__icontains=q) | qs.filter(full_name__icontains=q)
    role_filters = {
        "programmer": {"is_programmer": True},
        "client": {"is_client": True},
        "reviewer": {"is_reviewer": True},
        "admin": {"is_staff": True},
    }
    if role in role_filters:
        qs = qs.filter(**role_filters[role])
    return qs


@admin_router.patch("/users/{user_id}", response=AdminUserOut)
def admin_update_user(request, user_id: str, payload: AdminRolesIn):
    user = get_object_or_404(User, pk=user_id)
    changes = payload.dict(exclude_none=True)
    if user.pk == request.auth.pk and changes.get("is_active") is False:
        raise ApiError(400, "cannot_deactivate_self", "ما تكدر تعطّل حسابك.")
    for field, value in changes.items():
        setattr(user, field, value)
    if changes:
        user.save(update_fields=[*changes.keys(), "updated_at"])
        audit("admin.user_updated", actor=request.auth, target=user, data=changes, request=request)
    return user
