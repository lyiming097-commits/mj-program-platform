from rest_framework.routers import SimpleRouter
from .views import InventoryQueryFieldViewSet, MovementListFieldViewSet, DashboardWidgetViewSet, WarehouseParameterViewSet

router = SimpleRouter(trailing_slash=False)
router.register('inventory-query-fields', InventoryQueryFieldViewSet, basename='inventory-query-fields')
router.register('movement-list-fields', MovementListFieldViewSet, basename='movement-list-fields')
router.register('dashboard-widgets', DashboardWidgetViewSet, basename='dashboard-widgets')
router.register('parameters', WarehouseParameterViewSet, basename='parameters')
urlpatterns = router.urls
