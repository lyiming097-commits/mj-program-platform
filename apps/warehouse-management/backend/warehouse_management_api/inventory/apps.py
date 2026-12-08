from django.apps import AppConfig


class InventoryConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "warehouse_management_api.inventory"
    label = "warehouse_inventory"
