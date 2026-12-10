from celery import shared_task

from .models import AIPreReview, PreReviewStatus


@shared_task
def pre_review(review_id: str) -> str:
    from .services import run_pre_review

    review = (
        AIPreReview.objects.select_related("task__project", "task__milestone").filter(pk=review_id).first()
    )
    if review is None or review.status != PreReviewStatus.PENDING:
        return "skip"
    return run_pre_review(review).status
