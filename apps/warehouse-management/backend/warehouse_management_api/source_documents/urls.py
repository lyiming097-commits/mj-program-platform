from rest_framework.routers import SimpleRouter
from .views import PurchaseOrderViewSet, ProductionTaskViewSet, SalesRequestViewSet, ProductionRequisitionViewSet
from .outsourced_api import OutsourcedOrderViewSet

router = SimpleRouter(trailing_slash=False)
router.register('outsourced-orders', OutsourcedOrderViewSet, basename='source-outsourced-orders')
router.register('purchase-orders', PurchaseOrderViewSet, basename='source-purchase-orders')
router.register('production-tasks', ProductionTaskViewSet, basename='source-production-tasks')
router.register('sales-requests', SalesRequestViewSet, basename='source-sales-requests')
router.register('production-requisitions', ProductionRequisitionViewSet, basename='source-production-requisitions')
urlpatterns = router.urls
