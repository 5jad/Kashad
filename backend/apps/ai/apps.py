from django.apps import AppConfig


class AiConfig(AppConfig):
    name = "apps.ai"
    label = "ai"
    verbose_name = "الذكاء الاصطناعي"

    def ready(self) -> None:
        from . import signals  # noqa: F401
