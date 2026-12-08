from django.apps import AppConfig


class ProcurementIntegrationConfig(AppConfig):
    name = 'warehouse_management_api.integrations.procurement'
    label = 'warehouse_procurement'
    default_auto_field = 'django.db.models.BigAutoField'

    def ready(self):
        from . import signals  # noqa: F401
