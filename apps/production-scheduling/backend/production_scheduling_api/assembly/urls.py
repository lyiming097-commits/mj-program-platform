from django.urls import path
from .views import Sheets, Dispatch, Targets, Export, WarehouseDispatch
urlpatterns = [path("targets", Targets.as_view()), path("sheets", Sheets.as_view()), path("sheets/<uuid:pk>", Sheets.as_view()), path("sheets/<uuid:pk>/dispatch", Dispatch.as_view()), path('sheets/<uuid:pk>/export', Export.as_view())]
urlpatterns += [path('sheets/<uuid:pk>/warehouse-dispatch', WarehouseDispatch.as_view())]
