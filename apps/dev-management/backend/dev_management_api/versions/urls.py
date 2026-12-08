from django.urls import include, re_path
from rest_framework.routers import DefaultRouter

from .views import VersionBranchViewSet, VersionViewSet
from .main_permissions import MainAccessAPIView, MainPermissionsAPIView, MainPermissionDirectoryAPIView, MainPermissionUpdateAPIView, MainPermissionManagersAPIView


branch_router = DefaultRouter(trailing_slash=False)
branch_router.register("", VersionBranchViewSet, basename="version-branch")

version_router = DefaultRouter(trailing_slash=False)
version_router.register("", VersionViewSet, basename="version")

urlpatterns = [
    re_path(r"^main-access/?$", MainAccessAPIView.as_view()),
    re_path(r"^main-permissions/?$", MainPermissionsAPIView.as_view()),
    re_path(r"^main-permissions/directory/?$", MainPermissionDirectoryAPIView.as_view()),
    re_path(r"^main-permissions/managers/?$", MainPermissionManagersAPIView.as_view()),
    re_path(r"^main-permissions/(?P<kind>[\w-]+)/(?P<section>managers|access)/?$", MainPermissionUpdateAPIView.as_view()),
    re_path(r"^branches/?", include(branch_router.urls)),
]
urlpatterns += [*version_router.urls]
