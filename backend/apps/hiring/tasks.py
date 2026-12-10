from celery import shared_task

from . import services


@shared_task
def expire_engagements() -> int:
    return services.expire_due()


@shared_task
def remind_overdue_fees() -> int:
    return services.remind_overdue_fees()
