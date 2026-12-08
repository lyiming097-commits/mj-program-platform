from django.urls import include, path

from .views import (
    example_table_history,
    example_table_item,
    example_table_restore,
    example_table,
    employee_directory,
    health,
    health_live,
    health_ready,
    permission_directory,
    permissions_collection,
    session,
)


from . import catalog, spreadsheets
from .bom.api import legacy_endpoint

urlpatterns = [
    path("", include("material_management_api.bom.urls")),
    path("capabilities/", legacy_endpoint(catalog.capabilities)),
    path("materials/", legacy_endpoint(catalog.materials)),
    path("materials/export/", legacy_endpoint(spreadsheets.material_export)),
    path("materials/<uuid:record_id>/", legacy_endpoint(catalog.material_item)),
    path("materials/<uuid:record_id>/restore/", legacy_endpoint(catalog.material_restore)),
    path("materials/<uuid:record_id>/confirmation/", legacy_endpoint(catalog.material_confirmation)),
    path("boms/", legacy_endpoint(catalog.boms)),
    path("boms/<uuid:record_id>/", legacy_endpoint(catalog.bom_item)),
    path("boms/<uuid:record_id>/restore/", legacy_endpoint(catalog.bom_restore)),
    path("boms/<uuid:record_id>/export/", legacy_endpoint(spreadsheets.bom_export)),
    path("history/<str:kind>/<uuid:record_id>/", legacy_endpoint(catalog.history)),
    path("settings/", legacy_endpoint(catalog.settings)),
    path("imports/materials/preview/", legacy_endpoint(spreadsheets.import_preview)),
    path("imports/materials/apply/", legacy_endpoint(spreadsheets.import_apply)),
    path("health/", health, name="app-health"),
    path("health/live", health_live, name="app-health-live"),
    path("health/ready", health_ready, name="app-health-ready"),
    path("session/", session, name="session"),
    path("directory/employees", employee_directory, name="employee-directory"),
    path("permissions/directory", permission_directory, name="permission-directory"),
    path("permissions", permissions_collection, name="permissions"),
]
