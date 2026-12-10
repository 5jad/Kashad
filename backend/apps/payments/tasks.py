from celery import shared_task

from . import priority


@shared_task
def promote_priority_queue() -> int:
    return priority.promote_queue()
