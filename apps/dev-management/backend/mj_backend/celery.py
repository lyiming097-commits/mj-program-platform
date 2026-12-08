import os

from celery import Celery


os.environ.setdefault("DJANGO_SETTINGS_MODULE", "mj_backend.settings")

app = Celery("dev_management")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
