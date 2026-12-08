from django.urls import re_path
from .views import (DevelopmentMaterialFolderCreateView, DevelopmentMaterialFolderView, DevelopmentMaterialsView,
                    MaterialEntriesView, MaterialBatchView, MaterialDirectoriesView, MaterialFilesView,
                    MaterialFileView, MaterialFileDownloadView, MaterialDownloadView)

urlpatterns = [
    re_path(r"^entries/?$", MaterialEntriesView.as_view()),
    re_path(r"^batch/?$", MaterialBatchView.as_view()),
    re_path(r"^directories/?$", MaterialDirectoriesView.as_view()),
    re_path(r"^files/?$", MaterialFilesView.as_view()),
    re_path(r"^files/(?P<pk>\d+)/?$", MaterialFileView.as_view()),
    re_path(r"^files/(?P<pk>\d+)/download/?$", MaterialFileDownloadView.as_view()),
    re_path(r"^download/?$", MaterialDownloadView.as_view()),
    re_path(r"^$", DevelopmentMaterialsView.as_view()),
    re_path(r"^folders/?$", DevelopmentMaterialFolderCreateView.as_view()),
    re_path(r"^folders/(?P<pk>\d+)/?$", DevelopmentMaterialFolderView.as_view()),
]
