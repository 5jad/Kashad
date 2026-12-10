from celery import shared_task

from . import metrics


@shared_task
def snapshot_metrics() -> str:
    return str(metrics.snapshot().day)
