from django.urls import path
from .views import PolicyView, StockView, SnapshotView, ReservationView, TransferView
from .warehouse_summary import WarehouseCompaniesView, WarehouseSummaryView, WarehouseStockDetailView, WarehouseStockRefreshView, WarehouseStockExportView

urlpatterns = [
    path('warehouse-companies', WarehouseCompaniesView.as_view()),
    path('warehouse-summary', WarehouseSummaryView.as_view()),
    path('warehouse-summary/refresh', WarehouseStockRefreshView.as_view()),
    path('warehouse-summary/export', WarehouseStockExportView.as_view()),
    path('warehouse-summary/materials/<str:material_id>', WarehouseStockDetailView.as_view()),
    path("snapshots", SnapshotView.as_view()),
    path("policies", PolicyView.as_view()),
    path("policies/<uuid:pk>", PolicyView.as_view()),
    path("policies/<uuid:pk>/confirm-stock", StockView.as_view()),
    path("reservations", ReservationView.as_view()),
    path("transfers", TransferView.as_view()),
]
