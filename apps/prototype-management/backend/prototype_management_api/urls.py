"""Compose API routes without business logic; preserve existing public paths."""
from django.urls import include, path


from .audit.views import audit
from .school.views import internal_proxy, workspace_proxy

urlpatterns = [
    path("workspace/<path:resource>", workspace_proxy),
    path("audit/", audit, name="audit-list"),
    path("audit/<str:event_id>/", audit, name="audit-detail"),
    path('internal-prototypes/<path:resource>', internal_proxy),
    path('school/', include('prototype_management_api.school.urls')),
    path('', include('prototype_management_api.platform_api.urls')),
    path('', include('prototype_management_api.access.urls')),
    path('', include('prototype_management_api.prototypes.urls')),
]
