"""One versioned cumulative fact per procurement registration, shared by push and pull."""
from decimal import Decimal
from ..outbox import enqueue
from .models import ProcurementFinishedInbound

KIND = 'finished_inbound'
VOID = ('作废', '已作废', '已撤销', '已取消')


def representation(binding):
    doc = binding.inbound_order
    rows = list(doc.lines.select_related('material', 'lot', 'location').order_by('line_no'))
    valid = doc.status not in VOID
    received = sum((line.actual_quantity for line in rows), Decimal(0)) if valid and doc.arrival_verified else Decimal(0)
    posted = sum((line.actual_quantity for line in rows), Decimal(0)) if valid and doc.stock_posted else Decimal(0)
    source = binding.source_snapshot
    return {'registrationId': str(binding.registration_id), 'orderId': str(binding.registration_id),
        'taskId': str(binding.task_id), 'productId': str(binding.product_id), 'splitKey': binding.split_key,
        'ledgerId': str(binding.connection.ledger_id), 'companyId': str(doc.company_id),
        'warehouseId': str(doc.warehouse_id), 'warehouseName': doc.warehouse.name,
        'itemId': source['item']['itemId'], 'code': source['item']['code'], 'unit': source['item']['unit'],
        'contentSignature': binding.content_signature, 'registeredQuantity': format(Decimal(source['quantity']), '.6f'), 'receivedQuantity': format(received, '.6f'),
        'postedQuantity': format(posted, '.6f'), 'documentId': str(doc.pk), 'documentNumber': doc.document_no,
        'inboundType': doc.inbound_type, 'productionTaskId': str(doc.production_task_id) if doc.production_task_id else None,
        'productionTaskNumber': doc.production_task.task_no if doc.production_task_id else '',
        'status': doc.status, 'note': doc.note,
        'documents': [{'id': str(doc.pk), 'number': doc.document_no, 'lineId': str(line.pk),
            'productionOutputLineId': str(line.production_output_line_id) if line.production_output_line_id else None,
            'warehouseId': str(doc.warehouse_id), 'warehouseName': doc.warehouse.name,
            'locationId': str(line.location_id) if line.location_id else None, 'batch': line.batch_no,
            'status': doc.status, 'stockPosted': doc.stock_posted, 'documentDate': doc.document_date.isoformat(),
            'quantity': format(line.actual_quantity, '.6f')} for line in rows]}


def queue(binding, *, for_delivery=True):
    return enqueue(binding.connection, KIND, 'finished-inbound:' + str(binding.registration_id),
                   representation(binding), for_delivery=for_delivery)


def receipt_event(doc):
    binding = ProcurementFinishedInbound.objects.filter(inbound_order=doc).select_related('connection', 'inbound_order__warehouse').first()
    if binding:
        queue(binding)


def read_rows(connection, warehouses):
    allowed = {wh.pk for wh in warehouses}
    for binding in ProcurementFinishedInbound.objects.filter(connection=connection).select_related('connection', 'inbound_order__warehouse').order_by('pk'):
        if binding.inbound_order.warehouse_id not in allowed:
            from ....application.errors import DomainError
            raise DomainError('成品入库历史单据超出允许仓库，请核对绑定', code='WAREHOUSE_SCOPE_INVALID', status_code=409)
        message = queue(binding, for_delivery=False)
        yield {'kind': KIND, 'key': message.source_key, 'revision': message.revision, 'payload': message.payload}
