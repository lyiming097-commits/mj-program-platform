from django.apps import AppConfig


class MasterDataConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "warehouse_management_api.master_data"
    label = "warehouse_master_data"
