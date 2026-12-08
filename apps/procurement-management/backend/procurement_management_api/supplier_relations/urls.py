from django.urls import path

from . import views
from . import supply_views
from . import export_views
from . import directory_actions
from .supplier_deletion import SupplierDetail

from .filter_options import MaterialFilterOptions, SupplyFilterOptions

from . import return_views

urlpatterns = [
    path("return-controls", return_views.ReturnControls.as_view()),
    path("return-controls/filter-options", return_views.ReturnFilterOptions.as_view()),
    path("return-controls/export", return_views.ReturnExport.as_view()),
    path("return-controls/<uuid:pk>", return_views.ReturnControlDetail.as_view()),
    path("return-controls/<uuid:pk>/followups", return_views.ReturnControlFollowups.as_view()),
    path("return-controls/<uuid:pk>/close", return_views.ReturnControlClose.as_view()),
    path('materials/filter-options', MaterialFilterOptions.as_view()),
    path('supplies/filter-options', SupplyFilterOptions.as_view()),
    path("suppliers", directory_actions.SupplierCollection.as_view()),
    path("suppliers/<uuid:pk>", SupplierDetail.as_view()),
    path("suppliers/<uuid:pk>/company", directory_actions.SupplierOwnership.as_view()),
    path("materials/export", directory_actions.MaterialDirectoryExport.as_view()),
    path("materials", supply_views.Materials.as_view()),
    path("supply-suppliers", supply_views.SupplySuppliers.as_view()),
    path("supply-items", supply_views.SupplyItems.as_view()),
    path("supplies", supply_views.Supplies.as_view()),
    path("supplies/resolve", supply_views.SupplyResolve.as_view()),
    path("supplies/<uuid:pk>", supply_views.SupplyDetail.as_view()),
    path("agreements", views.AgreementCollection.as_view()),
    path("agreements/<uuid:pk>", views.AgreementDetailView.as_view()),
    path("agreements/<uuid:pk>/request", views.AgreementRequestView.as_view()),
    path("agreements/<uuid:pk>/close", views.AgreementCloseView.as_view()),
    path("<uuid:supplier_id>/overview", views.SupplierOverviewView.as_view()),
    path("<uuid:supplier_id>/export", export_views.SupplierExport.as_view()),
    path("<uuid:supplier_id>/orders", views.SupplierOrdersView.as_view()),
    path("<uuid:supplier_id>/records", views.SupplierRecordsView.as_view()),
    path("<uuid:supplier_id>/settlement-default", views.SettlementDefaultView.as_view()),
]
