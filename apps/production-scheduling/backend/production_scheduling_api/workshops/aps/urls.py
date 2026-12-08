from django.urls import path, re_path
from . import views
from ...material_availability import SheetMaterialAvailability
from ...master_tasks import views as masters

urlpatterns = [
    path('master-tasks/query', masters.List.as_view()),
    path('master-tasks/<uuid:pk>', masters.Detail.as_view()),
    path('production-sheets/production/<uuid:pk>/material-availability', SheetMaterialAvailability.as_view(), {'kind': 'production'}),
    path('production-sheets/assembly/<uuid:pk>/material-availability', SheetMaterialAvailability.as_view(), {'kind': 'assembly'}),
    path('context', views.Context.as_view()),
    path('gantt/pool/query', views.GanttPool.as_view()),
    path('gantt/calendar/query', views.GanttCalendar.as_view()),
    path('production-sheets/query', views.SheetList.as_view()),
    path('production-sheets/production/<uuid:pk>/export', views.SheetExport.as_view(), {'kind': 'production'}),
    path('production-sheets/assembly/<uuid:pk>/export', views.SheetExport.as_view(), {'kind': 'assembly'}),
    path('production-sheets/production/<uuid:pk>', views.SheetDetail.as_view(), {'kind': 'production'}),
    path('production-sheets/assembly/<uuid:pk>', views.SheetDetail.as_view(), {'kind': 'assembly'}),
    re_path(r'^(?P<view>tasks|gantt|capacity|exceptions)/query$', views.Query.as_view()),
    path('resources/<uuid:pk>', views.Resources.as_view()),
    path('calendars', views.Calendars.as_view()),
    path('transfers', views.Transfers.as_view()),
    path('transfers/preview', views.TransferPreview.as_view()),
    path('transfers/<uuid:pk>', views.Transfers.as_view()),
    path('plans', views.Plans.as_view()),
    path('plans/<uuid:pk>', views.Plans.as_view()),
    re_path(r'^plans/(?P<pk>[0-9a-f-]+)/(?P<action>auto|publish)$', views.PlanAction.as_view()),
    path('exceptions', views.Exceptions.as_view()),
    path('exceptions/<uuid:pk>', views.Exceptions.as_view()),
]
