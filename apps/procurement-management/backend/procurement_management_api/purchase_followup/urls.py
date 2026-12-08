from django.urls import path
from .views import QueryView, FilterOptionsView, ExportView
urlpatterns = [path("query",QueryView.as_view()),path("filter-options",FilterOptionsView.as_view()),path("export",ExportView.as_view())]
