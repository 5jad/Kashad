from celery import shared_task

from . import services


@shared_task
def expire_engagements() -> int:
    return services.expire_due()
