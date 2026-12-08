from django.urls import path
from .views import PermissionsView, PermissionDirectoryView, UserPreferenceView

urlpatterns = [path('permissions', PermissionsView.as_view(), name='permissions'),
               path('permissions/directory', PermissionDirectoryView.as_view(), name='permission-directory'),
               path('user-preferences', UserPreferenceView.as_view(), name='user-preferences')]
