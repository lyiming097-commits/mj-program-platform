from rest_framework.decorators import action
from ..platform_api.actor import actor_from_request
from ..application.errors import DomainError
from .base_views import OperationViewSet
from .models import InboundOrder, OutboundOrder, ProductionRequisition, TransferOrder, InventoryCount
from .serializers import InboundOrderSerializer, OutboundOrderSerializer, ProductionRequisitionSerializer, TransferOrderSerializer, InventoryCountSerializer
from .commands import InboundCreateInput, OutboundCreateInput, RequisitionInput, TransferInput, CountInput, ArrivalInput, PutawayInput, CountRecordInput
from ..application.inbound_posting import create_inbound, verify_arrival, assign_putaway, complete_inbound
from ..application.source_receipt import register_source_receipt
from ..application.outbound_posting import create_outbound, approve_outbound, post_outbound, archive_outbound
from ..application.requisition_posting import save_requisition, post_requisition, prepare_requisition
from ..application.transfer_posting import create_transfer, dispatch_transfer, receive_transfer
from ..application.count_posting import create_count, start_count, save_counted_quantity, confirm_count
from ..application.inbound_quality import inspect_receipt, inspect_receipts
from .commands import QualityInput, BatchQualityInput
from .printing import DocumentPrintActions
from .batch_views import InboundBatchActions
from ..integrations.procurement.preflight import ProcurementPreflightMixin
from .reservation_actions import ReservationIssueActions, ReservationCancelActions


class InboundViewSet(ProcurementPreflightMixin, InboundBatchActions, DocumentPrintActions, OperationViewSet):
    queryset = InboundOrder.objects.all()
    serializer_class = InboundOrderSerializer
    input_serializer_class = InboundCreateInput
    create_command = staticmethod(create_inbound)
    draft_states = ('草稿', '待上架')

    @action(detail=True,methods=['post'])
    def consumption(self,request,pk=None):
        from ..application.outsourced_consumption import consume_outsourced
        from .commands import ConsumptionInput
        data=self.command_data(ConsumptionInput)
        return self.command_response(consume_outsourced(pk,data,actor=actor_from_request(request),key=data.get('key')))

    @action(detail=True, methods=['post'], url_path='quality')
    def quality(self, request, pk=None):
        return self.command_response(inspect_receipt(pk,self.command_data(QualityInput),actor=actor_from_request(request)))

    @action(detail=False, methods=['post'], url_path='batch-quality')
    def batch_quality(self, request):
        return self.command_response(inspect_receipts(self.validate_input(BatchQualityInput),actor=actor_from_request(request)))

    @action(detail=True, methods=['post'], url_path='register-source')
    def register_source(self, request, pk=None):
        data = self.command_data(ArrivalInput)
        return self.command_response(register_source_receipt(pk, data, actor=actor_from_request(request), key=data.get('key'), version=data.get('version', data.get('revision'))))

    @action(detail=True, methods=['post'], url_path='verify-arrival')
    def verify_arrival(self, request, pk=None):
        data = self.command_data(ArrivalInput)
        return self.command_response(verify_arrival(pk, data, actor=actor_from_request(request), version=data.get('version', data.get('revision'))))

    @action(detail=True, methods=['post'])
    def putaway(self, request, pk=None):
        data = self.command_data(PutawayInput)
        return self.command_response(assign_putaway(pk, data, actor=actor_from_request(request), version=data.get('version', data.get('revision'))))

    @action(detail=True, methods=['post'], url_path='post')
    def post_stock(self, request, pk=None):
        data = self.command_data()
        version=data.get('version',data.get('revision'))
        return self.command_response(complete_inbound(pk, actor=actor_from_request(request), key=data.get('key'), version=version,payload=data if version is not None else None,zero_cost_confirmed=data.get('zeroCostConfirmed',False)))


class OutboundViewSet(ReservationIssueActions, DocumentPrintActions, OperationViewSet):
    queryset = OutboundOrder.objects.all()
    serializer_class = OutboundOrderSerializer
    input_serializer_class = OutboundCreateInput
    create_command = staticmethod(create_outbound)
    draft_states = ('待审核', '待拣货')

    @action(detail=True,methods=['post'])
    def prepare(self,request,pk=None):
        from ..application.sales_shipments import prepare_sales_shipment
        from .commands import ShipmentPrepareInput
        data=self.command_data(ShipmentPrepareInput)
        return self.command_response(prepare_sales_shipment(pk,data,actor=actor_from_request(request),version=data.get('version')))

    @action(detail=True, methods=['post'])
    def approve(self, request, pk=None):
        data = self.command_data()
        return self.command_response(approve_outbound(pk, actor=actor_from_request(request), version=data.get('version', data.get('revision'))))

    @action(detail=True, methods=['post'], url_path='post')
    def post_stock(self, request, pk=None):
        data = self.command_data()
        return self.command_response(post_outbound(pk, actor=actor_from_request(request), key=data.get('key')))

    @action(detail=True, methods=['post'])
    def archive(self, request, pk=None):
        data = self.command_data()
        return self.command_response(archive_outbound(pk, actor=actor_from_request(request), version=data.get('version', data.get('revision'))))


class RequisitionViewSet(ProcurementPreflightMixin, DocumentPrintActions, OperationViewSet):
    queryset = ProductionRequisition.objects.all()
    serializer_class = ProductionRequisitionSerializer
    input_serializer_class = RequisitionInput
    draft_states = ('草稿', '待补领')

    @staticmethod
    def create_command(data, *, actor):
        return save_requisition(data, actor=actor, version=None)

    def partial_update(self, request, *args, **kwargs):
        data = {**self.validate_input(), 'id': str(kwargs['pk'])}
        return self.command_response(save_requisition(data, actor=actor_from_request(request), version=data.get('revision', data.get('version'))))

    @action(detail=True, methods=['post'])
    def prepare(self, request, pk=None):
        data = self.command_data()
        return self.command_response(prepare_requisition(pk, actor=actor_from_request(request), version=data.get('version', data.get('revision'))))

    def transition(self,request,pk,action_name):
        from ..application.requisition_preparation import transition_requisition
        data=self.command_data()
        return self.command_response(transition_requisition(pk,action_name,actor=actor_from_request(request),version=data.get('version',data.get('revision'))))

    @action(detail=True,methods=['post'])
    def defer(self,request,pk=None):return self.transition(request,pk,'defer')

    @action(detail=True,methods=['post'])
    def reopen(self,request,pk=None):return self.transition(request,pk,'reopen')

    @action(detail=True, methods=['post'], url_path='post')
    def post_stock(self, request, pk=None):
        data = self.command_data(RequisitionInput)
        version = data.get('version', data.get('revision'))
        if version is None:
            raise DomainError('需要领料版本', code='REVISION_REQUIRED')
        return self.command_response(post_requisition(pk, actor=actor_from_request(request), key=data.get('key'), version=version, payload=data))


class TransferViewSet(ReservationCancelActions, DocumentPrintActions, OperationViewSet):
    queryset = TransferOrder.objects.all()
    serializer_class = TransferOrderSerializer
    input_serializer_class = TransferInput
    create_command = staticmethod(create_transfer)
    draft_states = ('待审核',)

    def get_object(self):
        row = super().get_object()
        scope = self.request.query_params.get('companyId')
        if self.request.method == 'GET' and scope not in (None, '', 'all'):
            from ..companies.scope import get_company
            company = get_company(scope)
            if company.pk not in (row.company_id, row.to_warehouse.company_id):
                raise DomainError('当前公司范围内无此调拨单', code='NOT_FOUND', status_code=404)
        return row

    def command_response(self, row, serializer_class=None):
        from rest_framework.response import Response
        return Response({'ok': True, 'item': self.get_serializer(row).data})

    def step(self,request,pk,action_name):
        from ..application.transfer_posting import transition_transfer
        data=self.command_data()
        return self.command_response(transition_transfer(pk,action_name,actor=actor_from_request(request),key=data.get('key'),version=data.get('version'),company_id=data['companyId']))

    @action(detail=True,methods=['post'])
    def approve(self,request,pk=None):return self.step(request,pk,'approve')

    @action(detail=True,methods=['post'])
    def prepare(self,request,pk=None):return self.step(request,pk,'prepare')

    @action(detail=True,methods=['post'])
    def arrive(self,request,pk=None):return self.step(request,pk,'arrive')

    @action(detail=True, methods=['post'], url_path='dispatch')
    def dispatch_stock(self, request, pk=None):
        data = self.command_data()
        return self.command_response(dispatch_transfer(pk, actor=actor_from_request(request), key=data.get('key'),version=data.get('version'),company_id=data['companyId']))

    @action(detail=True, methods=['post'])
    def receive(self, request, pk=None):
        if isinstance(request.data, dict) and set(request.data) - {'key', 'version', 'companyId', 'zeroCostConfirmed'}:
            raise DomainError('首期调拨只允许整单接收', code='PARTIAL_TRANSFER_UNSUPPORTED')
        data = self.command_data()
        return self.command_response(receive_transfer(pk, actor=actor_from_request(request), key=data.get('key'),version=data.get('version'),company_id=data['companyId'],zero_cost_confirmed=data.get('zeroCostConfirmed',False)))


class CountViewSet(OperationViewSet):
    queryset = InventoryCount.objects.all()
    serializer_class = InventoryCountSerializer
    input_serializer_class = CountInput
    create_command = staticmethod(create_count)
    draft_states = ('待开始', '盘点中')

    @action(detail=True, methods=['post'])
    def start(self, request, pk=None):
        data = self.command_data()
        return self.command_response(start_count(pk, actor=actor_from_request(request), version=data.get('version', data.get('revision'))))

    @action(detail=True, methods=['post'])
    def record(self, request, pk=None):
        data = self.command_data(CountRecordInput)
        return self.command_response(save_counted_quantity(pk, data, actor=actor_from_request(request), version=data.get('version', data.get('revision'))))

    @action(detail=True, methods=['post'])
    def confirm(self, request, pk=None):
        data = self.command_data()
        return self.command_response(confirm_count(pk, actor=actor_from_request(request), key=data.get('key'),zero_cost_confirmed=data.get('zeroCostConfirmed',False)))
