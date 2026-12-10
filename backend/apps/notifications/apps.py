from django.apps import AppConfig


class NotificationsConfig(AppConfig):
    name = "apps.notifications"
    label = "notifications"
    verbose_name = "التنبيهات"

    def ready(self) -> None:
        from . import signals  # noqa: F401
