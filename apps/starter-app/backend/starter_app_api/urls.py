from django.urls import path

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


urlpatterns = [
    path("health/", health, name="app-health"),
    path("health/live", health_live, name="app-health-live"),
    path("health/ready", health_ready, name="app-health-ready"),
    path("session/", session, name="session"),
    path("examples/table", example_table, name="example-table"),
    path("examples/table/history", example_table_history, name="example-table-history"),
    path("examples/table/<int:record_id>", example_table_item, name="example-table-item"),
    path("examples/table/<int:record_id>/restore", example_table_restore, name="example-table-restore"),
    path("directory/employees", employee_directory, name="employee-directory"),
    path("permissions/directory", permission_directory, name="permission-directory"),
    path("permissions", permissions_collection, name="permissions"),
]
