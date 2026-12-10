from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import Http404
from ninja import NinjaAPI
from ninja.errors import AuthenticationError, HttpError, ValidationError

from apps.accounts.api import admin_router as accounts_admin_router
from apps.accounts.api import router as accounts_router
from apps.ai.api import router as ai_router
from apps.assessments.api import review_router as assessments_review_router
from apps.assessments.api import router as assessments_router
from apps.catalog.api import router as catalog_router
from apps.core.api import router as core_router
from apps.core.errors import ApiError
from apps.core.state_machine import InvalidTransition
from apps.disputes.api import router as disputes_router
from apps.execution.api import review_router as execution_review_router
from apps.execution.api import router as execution_router
from apps.execution.api import webhook_router as github_webhook_router
from apps.hiring.api import admin_router as hiring_admin_router
from apps.hiring.api import router as hiring_router
from apps.notifications.api import router as notifications_router
from apps.organizations.api import admin_router as organizations_admin_router
from apps.organizations.api import router as organizations_router
from apps.payments.api import admin_router as payments_admin_router
from apps.payments.api import router as payments_router
from apps.payments.ledger import LedgerError
from apps.profiles.api import router as profiles_router
from apps.progress.api import public_router as certificates_router
from apps.progress.api import router as progress_router
from apps.projects.api import admin_router as projects_admin_router
from apps.projects.api import review_router as projects_review_router
from apps.projects.api import router as projects_router
from apps.quality.api import admin_router as quality_admin_router
from apps.quality.api import reviewer_router as quality_reviewer_router
from apps.tracks.api import admin_router as tracks_admin_router
from apps.tracks.api import router as tracks_router

api = NinjaAPI(
    title="KASHAD API",
    version="1",
    urls_namespace="api-v1",
    docs_url="/docs" if settings.DEBUG else None,
)


def _error(request, status: int, code: str, message: str, details: dict | None = None):
    return api.create_response(
        request, {"code": code, "message": message, "details": details or {}}, status=status
    )


@api.exception_handler(ApiError)
def on_api_error(request, exc: ApiError):
    return _error(request, exc.status, exc.code, exc.message, exc.details)


@api.exception_handler(ValidationError)
def on_validation_error(request, exc: ValidationError):
    return _error(request, 422, "validation_error", "البيانات المرسلة غير صحيحة.", {"errors": exc.errors})


@api.exception_handler(DjangoValidationError)
def on_model_validation_error(request, exc: DjangoValidationError):
    details = exc.message_dict if hasattr(exc, "error_dict") else {"__all__": exc.messages}
    return _error(request, 422, "validation_error", "البيانات المرسلة غير صحيحة.", {"fields": details})


@api.exception_handler(AuthenticationError)
def on_auth_error(request, exc):
    return _error(request, 401, "not_authenticated", "لازم تسجل دخول.")


@api.exception_handler(InvalidTransition)
def on_invalid_transition(request, exc: InvalidTransition):
    return _error(
        request,
        409,
        "invalid_transition",
        "هذا الإجراء غير مسموح بالحالة الحالية.",
        {"from": exc.current, "to": exc.target},
    )


@api.exception_handler(LedgerError)
def on_ledger_error(request, exc: LedgerError):
    # A guard tripped (would overdraw, unbalanced...). Nothing was written: the transaction rolled back.
    return _error(request, 409, "ledger_rejected", "الحركة المالية انرفضت لأنها تخالف قواعد الدفتر.")


@api.exception_handler(Http404)
def on_not_found(request, exc):
    return _error(request, 404, "not_found", "غير موجود.")


@api.exception_handler(HttpError)
def on_http_error(request, exc: HttpError):
    code = "csrf_failed" if "CSRF" in str(exc) else "http_error"
    return _error(request, exc.status_code, code, str(exc))


api.add_router("/", core_router)
api.add_router("/", accounts_router)
api.add_router("/", catalog_router)
api.add_router("/", profiles_router)
api.add_router("/", organizations_router)
api.add_router("/", assessments_router)
api.add_router("/review", assessments_review_router)
api.add_router("/", projects_router)
api.add_router("/review", projects_review_router)
api.add_router("/", execution_router)
api.add_router("/review", execution_review_router)
api.add_router("/", github_webhook_router)
api.add_router("/", progress_router)
api.add_router("/", certificates_router)
api.add_router("/", notifications_router)
api.add_router("/", disputes_router)
api.add_router("/", ai_router)
api.add_router("/", tracks_router)
api.add_router("/", hiring_router)
api.add_router("/", payments_router)
api.add_router("/", quality_reviewer_router)
api.add_router("/admin", quality_admin_router)
api.add_router("/admin", accounts_admin_router)
api.add_router("/admin", organizations_admin_router)
api.add_router("/admin", projects_admin_router)
api.add_router("/admin", tracks_admin_router)
api.add_router("/admin", hiring_admin_router)
api.add_router("/admin", payments_admin_router)
