from django.urls import include, path

from .platform_api.views import HealthView, ReadyView, SessionView, OverviewView, CandidateView
from .platform_api.employee_directory import EmployeeDirectoryView


urlpatterns = [
    path('health/', HealthView.as_view(), name='app-health'),
    path('health/live', HealthView.as_view(), name='app-health-live'),
    path('health/ready', ReadyView.as_view(), name='app-health-ready'),
    path('session/', SessionView.as_view(), name='session'),
    path('', include('warehouse_management_api.access.urls')),
    path('overview', OverviewView.as_view()),
    path('candidates', CandidateView.as_view()),
    path('directory/employees', EmployeeDirectoryView.as_view()),
    path('master-data/', include('warehouse_management_api.master_data.urls')),
    path('source-documents/', include('warehouse_management_api.source_documents.urls')),
    path('inventory/', include('warehouse_management_api.inventory.urls')),
    path('operations/', include('warehouse_management_api.operations.urls')),
    path('configuration/', include('warehouse_management_api.configuration.urls')),
    path('integrations/procurement/', include('warehouse_management_api.integrations.procurement.views')),
]
