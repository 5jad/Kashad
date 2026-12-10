from django.apps import AppConfig


class QualityConfig(AppConfig):
    name = "apps.quality"
    label = "quality"
    verbose_name = "رقابة جودة المراجعين"

    def ready(self) -> None:
        from . import signals  # noqa: F401
