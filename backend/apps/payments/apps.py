from django.apps import AppConfig


class PaymentsConfig(AppConfig):
    name = "apps.payments"
    label = "payments"
    verbose_name = "المال"

    def ready(self) -> None:
        from . import signals  # noqa: F401
