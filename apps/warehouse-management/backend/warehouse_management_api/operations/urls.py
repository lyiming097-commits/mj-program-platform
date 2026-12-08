from rest_framework.routers import SimpleRouter
from .views import InboundViewSet, OutboundViewSet, RequisitionViewSet, TransferViewSet, CountViewSet
from .source_views import PurchaseReceiptViewSet, ProductionReceiptViewSet, SalesShipmentViewSet, OutsourcedReceiptViewSet
from .return_api import PurchaseReturnViewSet
from .list_views import MovementSourcesViewSet, MovementRecordsViewSet
from .outbound_batch.views import OutboundBatchViewSet

router = SimpleRouter(trailing_slash=False)
router.register('outbound-batches', OutboundBatchViewSet, basename='outbound-batches')
router.register('movement-sources', MovementSourcesViewSet, basename='movement-sources')
router.register('movement-records', MovementRecordsViewSet, basename='movement-records')
router.register('purchase-returns', PurchaseReturnViewSet, basename='purchase-returns')
router.register('inbound', InboundViewSet, basename='inbound')
router.register('outbound', OutboundViewSet, basename='outbound')
router.register('requisitions', RequisitionViewSet, basename='requisitions')
router.register('transfers', TransferViewSet, basename='transfers')
router.register('counts', CountViewSet, basename='counts')
router.register('purchase-orders', PurchaseReceiptViewSet, basename='purchase-receipts')
router.register('outsourced-orders', OutsourcedReceiptViewSet, basename='outsourced-receipts')
router.register('production-tasks', ProductionReceiptViewSet, basename='production-receipts')
router.register('sales-requests', SalesShipmentViewSet, basename='sales-shipments')
urlpatterns = router.urls
