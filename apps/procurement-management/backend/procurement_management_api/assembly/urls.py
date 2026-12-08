from django.urls import path
from .views import Sheets, Targets, TargetStatus, Export, WarehouseDispatch
from ..task_handoff.views import RetiredLocalIssue
urlpatterns = [path("targets", Targets.as_view()), path("sheets", Sheets.as_view()), path("sheets/<uuid:pk>", Sheets.as_view()), path('sheets/<uuid:pk>/export', Export.as_view())]
urlpatterns += [path('sheets/<uuid:pk>/warehouse-dispatch', WarehouseDispatch.as_view())]
urlpatterns += [path('sheets/<uuid:pk>/dispatch', RetiredLocalIssue.as_view())]
urlpatterns += [path('targets/status', TargetStatus.as_view())]
