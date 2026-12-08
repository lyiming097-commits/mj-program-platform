from django.apps import AppConfig


class AppApiConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "procurement_management_api"

    def ready(self):
        from .workshops.arrival_events import connect
        connect()
