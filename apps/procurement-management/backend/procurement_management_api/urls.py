from .bootstrap import BootstrapView
from .pending_items import PendingItems, PendingSummary
from django.urls import include, path, re_path

from .views import (
    employee_directory,
    health,
    health_live,
    health_ready,
    permission_directory,
    permissions_collection,
    session,
)
from .warehouse_sync.views import SyncCollection, SyncDetail
from .warehouse_sync.reservations.history.views import HistoricalAudit, HistoricalCutover, HistoricalCommand


urlpatterns = [
    path('pending-items/summary', PendingSummary.as_view()),
    path('pending-items', PendingItems.as_view()),
    path("bootstrap", BootstrapView.as_view()),
    path('warehouse-sync/reservations/audit', HistoricalAudit.as_view()),
    path('warehouse-sync/reservations/cutover', HistoricalCutover.as_view()),
    path('warehouse-sync/reservations/commands/<uuid:pk>', HistoricalCommand.as_view()),
    path('warehouse-sync', SyncCollection.as_view()),
    path('warehouse-sync/<uuid:pk>', SyncDetail.as_view()),
    path("health/", health, name="app-health"),
    path("health/live", health_live, name="app-health-live"),
    path("health/ready", health_ready, name="app-health-ready"),
    path("session/", session, name="session"),
    path("directory/employees", employee_directory, name="employee-directory"),
    path("permissions/directory", permission_directory, name="permission-directory"),
    path("permissions", permissions_collection, name="permissions"),
]

urlpatterns += [
    path('production-task-sheets/', include('procurement_management_api.task_handoff.urls')),
    path("purchase-followup/", include("procurement_management_api.purchase_followup.urls")),
    re_path(r"^reminders(?:/|$)", include("procurement_management_api.reminders.urls")),
    path("workshops/", include("procurement_management_api.workshops.urls")),
    path("assembly/", include("procurement_management_api.assembly.urls")),
    path("access/", include("procurement_management_api.access.urls")),
    path("catalogs/", include("procurement_management_api.catalogs.urls")),
    re_path(r"^demands(?:/|$)", include("procurement_management_api.demands.urls")),
    re_path(r"^tasks(?:/|$)", include("procurement_management_api.tasks.urls")),
    re_path(r"^bom-runs(?:/|$)", include("procurement_management_api.bom.urls")),
    re_path(r"^bom-management(?:/|$)", include("procurement_management_api.bom.management_urls")),
    re_path(r"^purchases(?:/|$)", include("procurement_management_api.purchases.urls")),
    re_path(
        r"^purchase-returns(?:/|$)",
        include("procurement_management_api.purchases.return_urls"),
    ),
    re_path(r"^inventory(?:/|$)", include("procurement_management_api.inventory.urls")),
    re_path(
        r"^production-tasks(?:/|$)",
        include("procurement_management_api.production.urls"),
    ),
    re_path(r"^workbench(?:/|$)", include("procurement_management_api.workbench.urls")),
    re_path(
        r"^progress-views(?:/|$)",
        include("procurement_management_api.workbench.progress_urls"),
    ),
    re_path(
        r"^attachments(?:/|$)", include("procurement_management_api.attachments.urls")
    ),
    re_path(r"^audit(?:/|$)", include("procurement_management_api.audit.urls")),
    re_path(r"^settlement(?:/|$)", include("procurement_management_api.settlement.urls")),
    re_path(r"^supplier-relations(?:/|$)", include("procurement_management_api.supplier_relations.urls")),
    re_path(r"^settings(?:/|$)", include("procurement_management_api.settings.urls")),
]

from .commerce_bridge.views import Configuration as CommerceConfiguration, Retry as CommerceRetry
urlpatterns += [path("commerce-integration", CommerceConfiguration.as_view()), path("commerce-integration/inbox/<uuid:release_id>/retry", CommerceRetry.as_view())]

from .commerce_bridge.views import TaskBridge as CommerceTaskBridge, Inbox as CommerceInbox
urlpatterns += [path("tasks/<uuid:task_id>/commerce-source", CommerceTaskBridge.as_view()), path("commerce-integration/inbox", CommerceInbox.as_view())]

from .commerce_bridge.views import RefreshRequest as CommerceRefreshRequest, RefreshStatus as CommerceRefreshStatus
urlpatterns += [
    path("commerce-integration/refresh", CommerceRefreshRequest.as_view()),
    path("commerce-integration/refresh/<int:generation>", CommerceRefreshStatus.as_view()),
]
