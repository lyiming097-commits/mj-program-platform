from django.apps import AppConfig


class AppApiConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "production_order_new_api"

    def ready(self):
        from .procurement_bridge import guards  # noqa: F401
