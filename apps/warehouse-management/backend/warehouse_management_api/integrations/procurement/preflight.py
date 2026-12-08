"""HTTP adapters refresh bound sources before entering a business transaction."""
from django.db import connection

from ...application.errors import DomainError
from ...operations.models import InboundOrder, InboundOrderEvent
from .client import ProcurementClient
from .importer import apply_source
from .models import ProcurementSourceBinding
from .sync import source_failed


class ProcurementPreflightMixin:
    def validate_input(self, serializer_class=None):
        data = super().validate_input(serializer_class)
        from ...companies.scope import validate_payload_company
        model = self.queryset.model._meta.model_name
        action = getattr(self, 'action', '')
        # Let the durable command service validate and replay its original result,
        # even if the upstream becomes unavailable after the successful commit.
        key = data.get('key')
        replay = key and (InboundOrderEvent.objects.filter(command_token=key).exists()
            or InboundOrder.objects.filter(registration_token=key).exists()
            or InboundOrder.objects.filter(receipt_token=key).exists())
        if model == 'productionrequisition' and key:
            from ...operations.models import ProductionRequisitionEvent
            replay = replay or ProductionRequisitionEvent.objects.filter(command_token=key).exists()
        if replay:
            return data
        if model == 'productionrequisition':
            if action == 'create':
                task_ids = [data.get('taskId')]
                from ...source_documents.models import ProductionTask
                for task in ProductionTask.objects.filter(pk__in=task_ids):
                    validate_payload_company(data, task, required=True)
            else:
                documents = list(self.queryset.filter(pk=self.kwargs.get('pk')))
                for doc in documents:
                    validate_payload_company(data, doc, required=True)
                task_ids = [doc.production_task_id for doc in documents]
            check_feeding_sources(task_ids)
        if model in ('purchaseorder', 'outsourcedorder', 'productiontask') and action in ('receive', 'batch_receive'):
            ids = [self.kwargs['pk']] if action == 'receive' else [row['orderId'] for row in data.get('orders', [])]
            for obj in self.queryset.filter(pk__in=ids):
                validate_payload_company(data, obj, required=True)
            check_sources(**{{'purchaseorder':'purchase_ids', 'outsourcedorder':'outsourced_ids', 'productiontask':'production_ids'}[model]: ids})
        elif model == 'inboundorder' and action in ('quality', 'batch_quality', 'verify_arrival', 'putaway', 'post_stock',
                'batch_verify_arrival', 'batch_putaway', 'batch_post', 'register_source'):
            ids = [self.kwargs['pk']] if 'pk' in self.kwargs else [row['id'] for row in data.get('receipts', [])]
            for obj in self.queryset.filter(pk__in=ids):
                validate_payload_company(data, obj, required=True)
            check_sources(receipt_ids=ids)
        return data


def check_feeding_sources(task_ids, client=None):
    from .production.models import ProcurementProductionBinding
    from .production.feeding_importer import apply_feeding_source, source_failed
    bindings = list(ProcurementProductionBinding.objects.filter(production_task_id__in=task_ids).exclude(feeding_snapshot={}))
    if not bindings:
        return
    if connection.in_atomic_block and not connection.atomic_blocks[0]._from_testcase:
        raise RuntimeError('Production feeding preflight must run before the business transaction')
    transport = client or ProcurementClient()
    for binding in bindings:
        source = transport.production_source(binding.task_id, purpose='feeding')
        try:
            refreshed = apply_feeding_source(binding.connection_id, source)
        except DomainError as exc:
            source_failed(binding.connection_id, source, exc.message)
            raise
        if refreshed.feeding_error:
            raise DomainError(refreshed.feeding_error, code='PROCUREMENT_SOURCE_BLOCKED', status_code=409)


def check_sources(*, purchase_ids=(), outsourced_ids=(), production_ids=(), receipt_ids=(), client=None):
    from django.db.models import Q
    receipts = InboundOrder.objects.filter(pk__in=receipt_ids)
    purchase_ids = list(purchase_ids) + list(receipts.exclude(purchase_order=None).values_list('purchase_order_id', flat=True))
    outsourced_ids = list(outsourced_ids) + list(receipts.exclude(outsourced_order=None).values_list('outsourced_order_id', flat=True))
    production_ids = list(production_ids) + list(receipts.exclude(production_task=None).values_list('production_task_id', flat=True))
    from .production.models import ProcurementProductionBinding
    production_bindings = list(ProcurementProductionBinding.objects.filter(production_task_id__in=production_ids).select_related('connection'))
    bindings = list(ProcurementSourceBinding.objects.filter(Q(purchase_order_id__in=purchase_ids) |
        Q(outsourced_order_id__in=outsourced_ids)).select_related('connection').order_by('order_id'))
    if not bindings and not production_bindings:
        return
    if connection.in_atomic_block and not connection.atomic_blocks[0]._from_testcase:
        raise RuntimeError('Procurement preflight must run before the business transaction')
    transport = client or ProcurementClient()
    for binding in production_bindings:
        from .production.importer import apply_source as apply_production, source_failed as production_failed
        source = transport.production_source(binding.task_id)
        try:
            refreshed = apply_production(binding.connection_id, source)
        except DomainError as exc:
            production_failed(binding.connection_id, source, exc.message)
            raise
        if refreshed.status != 'ready':
            raise DomainError(refreshed.error or '生产来源已失效', code='PROCUREMENT_SOURCE_BLOCKED', status_code=409)
    for binding in bindings:
        source = transport.source(binding.order_id)
        try:
            refreshed = apply_source(binding.connection_id, source)
        except DomainError as exc:
            source_failed(binding.connection_id, source, exc.message)
            raise
        if refreshed.status != 'ready':
            raise DomainError(refreshed.error or '采购来源当前不可办理', code='PROCUREMENT_SOURCE_BLOCKED', status_code=409)
