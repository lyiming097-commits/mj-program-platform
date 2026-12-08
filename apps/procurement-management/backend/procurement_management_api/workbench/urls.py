from django.urls import path, re_path
from .views import WorkbenchView, ExportView, PreferenceView
from .list_views import ListQueryView, FilterOptionsView, ListExportView

urlpatterns = [
    path("", WorkbenchView.as_view()),
    path("export", ExportView.as_view()),
    path("preferences", PreferenceView.as_view()),
    path("query", ListQueryView.as_view()),
    path("filter-options", FilterOptionsView.as_view()),
    re_path(
        r"^(?P<mode>workflow|progress|plan|technical|summary)$", WorkbenchView.as_view()
    ),
]
