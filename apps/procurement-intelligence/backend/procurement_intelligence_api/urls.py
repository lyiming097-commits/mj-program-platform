from django.urls import path

from .views import (
    example_table_history,
    example_table_item,
    example_table_restore,
    example_table,
    health,
    health_live,
    health_ready,
    permission_directory,
    permissions_collection,
    procurement_announcement_item,
    procurement_announcements_collection,
    procurement_source_groups,
    public_procurement_announcements,
    session,
)


urlpatterns = [
    path("health/", health, name="app-health"),
    path("health/live", health_live, name="app-health-live"),
    path("health/ready", health_ready, name="app-health-ready"),
    path("session/", session, name="session"),
    path("announcements", procurement_announcements_collection, name="procurement-announcements"),
    path("announcements/<str:announcement_id>", procurement_announcement_item, name="procurement-announcement"),
    path("source-groups", procurement_source_groups, name="procurement-source-groups"),
    path("open/v1/announcements", public_procurement_announcements, name="public-procurement-announcements"),
    path("examples/table", example_table, name="example-table"),
    path("examples/table/history", example_table_history, name="example-table-history"),
    path("examples/table/<int:record_id>", example_table_item, name="example-table-item"),
    path("examples/table/<int:record_id>/restore", example_table_restore, name="example-table-restore"),
    path("permissions/directory", permission_directory, name="permission-directory"),
    path("permissions", permissions_collection, name="permissions"),
]
