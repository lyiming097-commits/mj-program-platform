from django.urls import include, path

from warehouse_management_api.platform_api.views import HealthView, ReadyView


urlpatterns = [
    path('api/internal/warehouse-management/v1/procurement/', include('warehouse_management_api.integrations.procurement.read_api.urls')),
    path("api/health/", HealthView.as_view(), name="health"),
    path("api/health/live", HealthView.as_view(), name="health-live"),
    path("api/health/ready", ReadyView.as_view(), name="health-ready"),
    path("api/warehouse-management/", include("warehouse_management_api.urls")),
]
