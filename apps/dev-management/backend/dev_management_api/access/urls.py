from django.urls import path
from .external_people import ExternalPeopleAPIView, ExternalPersonAPIView

from .views import (
    CanvasPreferenceAPIView,
    EmployeeDirectoryAPIView,
    GeneralConfigurationAPIView,
    PermissionDirectoryAPIView,
    PermissionsAPIView,
    RequirementTreePreferenceAPIView,
)


urlpatterns = [
    path("external-people", ExternalPeopleAPIView.as_view(), name="external-people"),
    path("external-people/<uuid:person_id>", ExternalPersonAPIView.as_view(), name="external-person"),
    path("settings/general", GeneralConfigurationAPIView.as_view(), name="general-configuration"),
    path("settings/canvas-preference", CanvasPreferenceAPIView.as_view(), name="canvas-preference"),
    path("settings/requirement-tree-preference", RequirementTreePreferenceAPIView.as_view(), name="requirement-tree-preference"),
    path("permissions", PermissionsAPIView.as_view(), name="permissions"),
    path("permissions/directory", PermissionDirectoryAPIView.as_view(), name="permission-directory"),
    path("directory/employees", EmployeeDirectoryAPIView.as_view(), name="employee-directory"),
]
