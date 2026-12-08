from django.urls import path

from .views import health, health_live, health_ready, organization_directory


urlpatterns = [
    path("health/", health, name="app-health"),
    path("health/live", health_live, name="app-health-live"),
    path("health/ready", health_ready, name="app-health-ready"),
    path("organization/directory", organization_directory, name="organization-directory"),
]
