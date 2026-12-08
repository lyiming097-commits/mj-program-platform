from django.urls import path, re_path, include
from . import views
from . import board_views
from .production_sheets import views as production_sheets
from .group_issue import views as group_issue
from ..material_availability import TaskMaterialAvailability

urlpatterns = [
    path('aps/', include('production_scheduling_api.workshops.aps.urls')),
    path('production-sheet-candidates', production_sheets.Candidates.as_view()),
    path('production-sheets', production_sheets.Sheets.as_view()),
    path('production-sheets/<uuid:pk>', production_sheets.Sheets.as_view()),
    path('production-sheets/<uuid:pk>/export', production_sheets.Export.as_view()),
    path('production-sheets/<uuid:pk>/issue-context', group_issue.Context.as_view()),
    path('production-sheets/<uuid:pk>/issue', group_issue.Issue.as_view()),
    path("orders", board_views.Orders.as_view()),
    path("export", board_views.Export.as_view()),
    path("tasks/<uuid:pk>/schedule-context", board_views.ScheduleContext.as_view()),
    path("board", views.Board.as_view()),
    path("configurations", views.Configurations.as_view()),
    path("sources", views.Sources.as_view()),
    path("sources/<uuid:pk>/issue", views.Issue.as_view()),
    path('sources/<uuid:pk>/issue-context', board_views.IssueContext.as_view()),
    path("tasks/<uuid:pk>", views.Task.as_view()),
    path('tasks/<uuid:pk>/material-availability', TaskMaterialAvailability.as_view()),
    re_path(r"^tasks/(?P<pk>[0-9a-f-]+)/(?P<action>plan|feeding-plan|convert-routing|reports|handoffs|warehouse-requests)$", views.TaskCommand.as_view()),
    path("configurations/<uuid:pk>", views.Configure.as_view()),
    path("configurations/<uuid:pk>/reorder", views.Reorder.as_view()),
    path("warehouse-requests/<uuid:pk>/receipt", views.Receipt.as_view()),
]
