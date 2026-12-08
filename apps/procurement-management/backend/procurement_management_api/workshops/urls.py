from django.urls import path, re_path
from . import views
from .production_sheets import views as production_sheets
from ..task_handoff.views import RetiredLocalIssue

urlpatterns = [
    path('production-sheets/<uuid:pk>/issue', RetiredLocalIssue.as_view()),
    path('production-sheets/<uuid:pk>/issue-context', RetiredLocalIssue.as_view()),
    path('production-sheet-candidates', production_sheets.Candidates.as_view()),
    path('production-sheets', production_sheets.Sheets.as_view()),
    path('production-sheets/<uuid:pk>', production_sheets.Sheets.as_view()),
    path('production-sheets/<uuid:pk>/export', production_sheets.Export.as_view()),
    path("board", views.Board.as_view()),
    path("configurations", views.Configurations.as_view()),
    path("tasks/<uuid:pk>", views.Task.as_view()),
    re_path(r"^tasks/(?P<pk>[0-9a-f-]+)/(?P<action>reports|handoffs|warehouse-requests)$", views.TaskCommand.as_view()),
    path("warehouse-requests/<uuid:pk>/receipt", views.Receipt.as_view()),
]
