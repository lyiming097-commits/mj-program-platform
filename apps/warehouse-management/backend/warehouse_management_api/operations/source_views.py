from rest_framework.decorators import action
from rest_framework.viewsets import GenericViewSet
from ..platform_api.viewsets import ResourceAccessMixin
from ..platform_api.actor import actor_from_request
from ..companies.scope import validate_payload_company
from ..source_documents.models import PurchaseOrder, ProductionTask, SalesRequest
from .serializers import InboundOrderSerializer, OutboundOrderSerializer
from .commands import ReceiptInput, SalesShipInput
from .base_views import OperationViewSet
from ..application.purchase_receipt import receive_purchase
from ..application.production_receipt import receive_production
from ..application.production_receipt import receive_outsourced
from ..source_documents.models import OutsourcedOrder
from ..application.outbound_posting import ship_sales
from .commands import BatchReceiptInput
from ..integrations.procurement.preflight import ProcurementPreflightMixin


class SourceCommandViewSet(ProcurementPreflightMixin, ResourceAccessMixin, GenericViewSet):
    def execute(self, command, schema, output, pk):
        data = self.validate_input(schema)
        validate_payload_company(data, self.get_object())
        row = command(pk, data, actor=actor_from_request(self.request), key=data.get('key'))
        return OperationViewSet.command_response(self, row, output)


class PurchaseReceiptViewSet(SourceCommandViewSet):
    queryset = PurchaseOrder.objects.all()

    @action(detail=False, methods=['post'], url_path='batch-receive')
    def batch_receive(self, request):
        from ..application.purchase_receipt import receive_purchases
        return OperationViewSet.command_response(self,receive_purchases(self.validate_input(BatchReceiptInput),actor=actor_from_request(request)),InboundOrderSerializer)

    @action(detail=True, methods=['post'])
    def receive(self, request, pk=None):
        return self.execute(receive_purchase, ReceiptInput, InboundOrderSerializer, pk)


class ProductionReceiptViewSet(SourceCommandViewSet):
    queryset = ProductionTask.objects.all()

    @action(detail=False, methods=['post'], url_path='batch-receive')
    def batch_receive(self, request):
        from ..application.batch_inbound.registration import receive_sources
        from .batch_commands import BatchSourceInput
        return OperationViewSet.command_response(self, receive_sources('production_output', self.validate_input(BatchSourceInput), actor=actor_from_request(request)), InboundOrderSerializer)

    @action(detail=True, methods=['post'])
    def receive(self, request, pk=None):
        return self.execute(receive_production, ReceiptInput, InboundOrderSerializer, pk)


class OutsourcedReceiptViewSet(SourceCommandViewSet):
    queryset = OutsourcedOrder.objects.all()

    @action(detail=False, methods=['post'], url_path='batch-receive')
    def batch_receive(self, request):
        from ..application.batch_inbound.registration import receive_sources
        from .batch_commands import BatchSourceInput
        return OperationViewSet.command_response(self, receive_sources('outsourced', self.validate_input(BatchSourceInput), actor=actor_from_request(request)), InboundOrderSerializer)

    @action(detail=True, methods=['post'])
    def receive(self, request, pk=None):
        return self.execute(receive_outsourced, ReceiptInput, InboundOrderSerializer, pk)


class SalesShipmentViewSet(SourceCommandViewSet):
    queryset = SalesRequest.objects.all()

    @action(detail=True, methods=['post'])
    def ship(self, request, pk=None):
        return self.execute(ship_sales, SalesShipInput, OutboundOrderSerializer, pk)
