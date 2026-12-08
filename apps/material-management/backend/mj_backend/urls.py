from django.urls import include, path

from material_management_api.views import health, health_live, health_ready


from material_management_api.bom import internal, internal_materials

urlpatterns = [
    path("api/internal/material-catalog/boms/", internal.boms),
    path("api/internal/material-catalog/materials/", internal_materials.product_catalog_materials),
    path("api/internal/material-catalog/status/", internal.status),
    path("api/internal/material-catalog/revoke-freeze/", internal.revoke_freeze),
    path("api/health/", health, name="health"),
    path("api/health/live", health_live, name="health-live"),
    path("api/health/ready", health_ready, name="health-ready"),
    path("api/material-management/", include("material_management_api.urls")),
]
