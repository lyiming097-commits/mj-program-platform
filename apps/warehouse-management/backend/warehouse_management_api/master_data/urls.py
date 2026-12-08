from rest_framework.routers import SimpleRouter
from django.urls import path, include
from .barcode_views import BarcodeLabelViewSet, ScanView
from .categories.views import MaterialCategoryViewSet
from .views import WarehouseViewSet, WarehouseLocationViewSet, MaterialViewSet, MaterialCompanyProfileViewSet, MaterialTreeRelationViewSet, BarcodeRuleViewSet, BarcodeLabelWarehouseScopeViewSet

router = SimpleRouter(trailing_slash=False)
router.register('warehouses', WarehouseViewSet, basename='warehouses')
router.register('locations', WarehouseLocationViewSet, basename='locations')
router.register('materials', MaterialViewSet, basename='materials')
router.register('material-categories', MaterialCategoryViewSet, basename='material-categories')
router.register('material-company-profiles', MaterialCompanyProfileViewSet, basename='material-company-profiles')
router.register('material-tree', MaterialTreeRelationViewSet, basename='material-tree')
router.register('barcode-rules', BarcodeRuleViewSet, basename='barcode-rules')
router.register('barcode-labels', BarcodeLabelViewSet, basename='barcode-labels')
router.register('barcode-scopes', BarcodeLabelWarehouseScopeViewSet, basename='barcode-scopes')
urlpatterns = [path('scan', ScanView.as_view()), path('', include('warehouse_management_api.companies.urls'))] + router.urls
