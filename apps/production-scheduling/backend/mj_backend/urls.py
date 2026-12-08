from django.urls import include, path

from production_scheduling_api.views import health, health_live, health_ready


urlpatterns = [
    path("api/internal/production-scheduling/v1/", include("production_scheduling_api.production_bridge.urls")),
    path("api/health/", health, name="health"),
    path("api/health/live", health_live, name="health-live"),
    path("api/health/ready", health_ready, name="health-ready"),
    path("api/production-scheduling/", include("production_scheduling_api.urls")),
]
