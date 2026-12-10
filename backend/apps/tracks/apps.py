from django.apps import AppConfig


class TracksConfig(AppConfig):
    name = "apps.tracks"
    label = "tracks"
    verbose_name = "المسارات وطلبات المهارات"

    def ready(self) -> None:
        from . import signals  # noqa: F401
