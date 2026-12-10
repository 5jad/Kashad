from celery import shared_task

from . import services


@shared_task
def auto_accept() -> int:
    return services.auto_accept_overdue()


@shared_task
def close_warranty() -> int:
    return services.close_due()
