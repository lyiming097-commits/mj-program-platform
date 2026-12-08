from django.urls import path
from . import views
from .linked_accounts import resolve_linked_permissions


urlpatterns = [
    path('internal/linked-account-permissions/', resolve_linked_permissions, name='linked-account-permissions'),
    path('permissions/directory', views.permission_directory, name='permission-directory'),
    path('permissions', views.permissions_collection, name='permissions'),
]
