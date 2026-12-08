from django.urls import include, path

from production_order_new_api.views import health, health_live, health_ready


urlpatterns = [
    path("api/internal/production-order-new/procurement/", include("production_order_new_api.procurement_bridge.urls")),
    path("api/health/", health, name="health"),
    path("api/health/live", health_live, name="health-live"),
    path("api/health/ready", health_ready, name="health-ready"),
    path("api/production-order-new/", include("production_order_new_api.urls")),
]
