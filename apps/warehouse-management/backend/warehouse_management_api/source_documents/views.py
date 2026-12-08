from ..platform_api.viewsets import WarehouseReadOnlyViewSet
from .models import PurchaseOrder, ProductionTask, SalesRequest
from .serializers import PurchaseOrderSerializer, ProductionTaskSerializer, SalesRequestSerializer
from ..operations.models import ProductionRequisition
from ..operations.serializers import ProductionRequisitionSerializer
from .selectors.read_optimization import SourceReadQueryMixin

class PurchaseOrderViewSet(SourceReadQueryMixin, WarehouseReadOnlyViewSet):
    queryset = PurchaseOrder.objects.all()
    serializer_class = PurchaseOrderSerializer

class ProductionTaskViewSet(SourceReadQueryMixin, WarehouseReadOnlyViewSet):
    queryset = ProductionTask.objects.all()
    serializer_class = ProductionTaskSerializer

class SalesRequestViewSet(SourceReadQueryMixin, WarehouseReadOnlyViewSet):
    queryset = SalesRequest.objects.all()
    serializer_class = SalesRequestSerializer

class ProductionRequisitionViewSet(WarehouseReadOnlyViewSet):
    queryset = ProductionRequisition.objects.all()
    serializer_class = ProductionRequisitionSerializer
