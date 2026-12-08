from django.urls import include, path

from procurement_management_api.views import health, health_live, health_ready


urlpatterns = [
    path("api/internal/procurement-management/commerce/", include("procurement_management_api.commerce_bridge.urls")),
    path("api/internal/procurement-management/production/v1/", include("procurement_management_api.production_bridge.urls")),
    path('api/internal/warehouse-collaboration/', include('procurement_management_api.warehouse.collaboration_urls')),
    path("api/health/", health, name="health"),
    path("api/health/live", health_live, name="health-live"),
    path("api/health/ready", health_ready, name="health-ready"),
    path("api/procurement-management/", include("procurement_management_api.urls")),
]
