from rest_framework.routers import SimpleRouter
from django.urls import path
from .report_views import InventoryReportViewSet
from .views import BalanceViewSet, LedgerViewSet, AgingViewSet, AdjustmentViewSet, InitialImportViewSet, CountViewSet

router = SimpleRouter(trailing_slash=False)
router.register('balances', BalanceViewSet, basename='balances')
router.register('ledger', LedgerViewSet, basename='ledger')
router.register('aging', AgingViewSet, basename='aging')
router.register('adjustments', AdjustmentViewSet, basename='adjustments')
router.register('initial-imports', InitialImportViewSet, basename='initial-imports')
router.register('counts', CountViewSet, basename='inventory-counts')
urlpatterns = [
    path('reports/ledger', InventoryReportViewSet.as_view({'get': 'ledger'})),
] + router.urls
