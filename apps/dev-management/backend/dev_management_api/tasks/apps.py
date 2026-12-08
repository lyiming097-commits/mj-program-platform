from django.apps import AppConfig


class TasksConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "dev_management_api.tasks"
    label = "dev_management_tasks"
