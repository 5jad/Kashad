from django.contrib.contenttypes.models import ContentType
from django.http import HttpRequest

from .models import AuditLog


def client_ip(request: HttpRequest | None) -> str | None:
    if request is None:
        return None
    # Behind Cloudflare the real client IP is in CF-Connecting-IP.
    return request.headers.get("CF-Connecting-IP") or request.META.get("REMOTE_ADDR")


def audit(action: str, *, actor=None, target=None, data: dict | None = None, request=None) -> AuditLog:
    return AuditLog.objects.create(
        actor=actor if getattr(actor, "is_authenticated", False) else None,
        action=action,
        # get_for_model on the instance also works for lazy wrappers such as request.user
        content_type=ContentType.objects.get_for_model(target) if target is not None else None,
        object_id=str(target.pk) if target is not None else "",
        data=data or {},
        ip=client_ip(request),
    )
