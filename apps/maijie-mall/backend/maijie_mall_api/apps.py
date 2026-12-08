from django.apps import AppConfig


class AppApiConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "maijie_mall_api"

    def ready(self):
        from . import anomaly_signals  # noqa: F401
