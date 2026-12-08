from django.urls import path

from .views import (
    health,
    health_live,
    health_ready,
    permission_directory,
    permissions_collection,
    session,
)


urlpatterns = [
    path("health/", health, name="app-health"),
    path("health/live", health_live, name="app-health-live"),
    path("health/ready", health_ready, name="app-health-ready"),
    path("session/", session, name="session"),
    path("permissions/directory", permission_directory, name="permission-directory"),
    path("permissions", permissions_collection, name="permissions"),
]
from . import design
urlpatterns += [
    path("tasks", design.collection),
    path("tasks/<uuid:task_id>", design.item),
    path("tasks/<uuid:task_id>/drawings", design.upload),
    path("tasks/<uuid:task_id>/drawings/<uuid:drawing_id>/remove", design.remove_drawing),
    path("tasks/<uuid:task_id>/<str:action>", design.action),
    path("drawings/<uuid:drawing_id>/download", design.download),
    path("directory/designers", design.directory),
    path("internal/commerce", design.commerce),
]
