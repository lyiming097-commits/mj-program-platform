from django.urls import path, re_path
from .views import CatalogView, CompanySubjectDirectoryView, LedgerManagementCollectionView, LedgerManagementDetailView

urlpatterns = [
    path("ledgers/manage", LedgerManagementCollectionView.as_view()),
    path("ledgers/manage/<uuid:pk>", LedgerManagementDetailView.as_view()),
    path("company-subjects", CompanySubjectDirectoryView.as_view()),
    re_path(
        r"^(?P<resource>ledgers|series|products|items|suppliers|supplier-profiles)$",
        CatalogView.as_view(),
    ),
    re_path(
        r"^(?P<resource>ledgers|series|products|items|suppliers|supplier-profiles)/(?P<pk>[0-9a-f-]{36})$",
        CatalogView.as_view(),
    ),
]
