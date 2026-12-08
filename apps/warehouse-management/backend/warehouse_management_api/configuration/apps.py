from django.apps import AppConfig


class ConfigurationConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "warehouse_management_api.configuration"
    label = "warehouse_configuration"
