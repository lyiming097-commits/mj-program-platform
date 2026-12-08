from django.urls import path, include
from . import views
from .bootstrap import Bootstrap, Preferences, Ledgers, People, Items
from .workshops.process_views import ProcessRoutes, ProcessRoute
from .workshops.process_definition_views import Definitions, Definition
from .attachments.api import Attachments
from .process_materials.views import Materials, Material, Unit, Sync

from .integration_views import AdapterIngress

urlpatterns = [
    path('received-task-sheets/', include('production_scheduling_api.task_handoff.urls')),
    path('integrations/<str:kind>', AdapterIngress.as_view()),
    path('health/', views.health), path('health/live', views.health_live), path('health/ready', views.health_ready),
    path('session/', views.session), path('bootstrap', Bootstrap.as_view()),
    path('preferences', Preferences.as_view()), path('access/people', People.as_view()),
    path('ledgers', Ledgers.as_view()), path('ledgers/<uuid:pk>', Ledgers.as_view()),
    path('items', Items.as_view()), path('directory/employees', views.employee_directory),
    path('permissions/directory', views.permission_directory), path('permissions', views.permissions_collection),
    path('settings/process-definitions', Definitions.as_view()),
    path('settings/process-definitions/', Definitions.as_view()),
    path('settings/process-definitions/<str:code>', Definition.as_view()),
    path('settings/process-routes', ProcessRoutes.as_view()),
    path('settings/process-routes/<uuid:item_id>', ProcessRoute.as_view()),
    path('settings/process-materials', Materials.as_view()),
    path('settings/process-materials/<str:key>/unit', Unit.as_view()),
    path('settings/process-materials/<str:key>', Material.as_view()),
    path('settings/process-material-sync', Sync.as_view()),
    path('workshops/', include('production_scheduling_api.workshops.urls')),
    path('assembly/', include('production_scheduling_api.assembly.urls')),
    path('attachments', Attachments.as_view()), path('attachments/<uuid:pk>', Attachments.as_view()),
]
