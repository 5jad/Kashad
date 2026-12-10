from collections import defaultdict

from celery import shared_task
from django.utils import timezone

from apps.core.email import frontend_url, send

from .models import Notification


@shared_task(autoretry_for=(Exception,), retry_backoff=120, max_retries=3)
def email_notifications(ids: list[str]) -> int:
    count = 0
    for n in Notification.objects.select_related("user").filter(pk__in=ids, emailed_at__isnull=True):
        send(
            n.user.email,
            n.title,
            [f"مرحبا {n.user.full_name}،", n.body or n.title],
            ("افتح بكاشاد", frontend_url(n.url or "/dashboard")),
        )
        n.emailed_at = timezone.now()
        n.save(update_fields=["emailed_at", "updated_at"])
        count += 1
    return count


@shared_task
def daily_digest() -> int:
    """One email per user with the unread notifications they have not been emailed about."""
    pending = defaultdict(list)
    for n in Notification.objects.select_related("user").filter(
        read_at__isnull=True, emailed_at__isnull=True, user__is_active=True
    ):
        pending[n.user].append(n)
    for user, items in pending.items():
        lines = [f"• {n.title}" for n in items[:15]]
        if len(items) > 15:
            lines.append(f"و {len(items) - 15} تنبيهات ثانية.")
        send(
            user.email,
            f"عندك {len(items)} تنبيهات جديدة بكاشاد",
            [f"مرحبا {user.full_name}، هذا ملخص اللي صار:", *lines],
            ("شوف التنبيهات", frontend_url("/notifications")),
        )
        Notification.objects.filter(pk__in=[n.pk for n in items]).update(emailed_at=timezone.now())
    return len(pending)
