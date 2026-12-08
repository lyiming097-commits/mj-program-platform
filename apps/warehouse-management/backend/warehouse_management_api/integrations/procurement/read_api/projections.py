"""Business facts, before transport versioning. Quantities always keep six decimals."""
from decimal import Decimal
from collections import defaultdict
from ....application.errors import DomainError
from ....inventory.models import InventoryBalance
from ....master_data.models import Material
from ....operations.models import InboundOrderLine, OutboundOrderLine, PurchaseReturnLine
from ....source_documents.models import PurchaseOrderLine, OutsourcedOrderLine, ProductionOutputLine, SalesRequestLine

ZERO = Decimal(0)
QUANTITIES = ('registeredQuantity', 'receivedQuantity', 'inspectedQuantity', 'acceptedQuantity',
              'rejectedQuantity', 'postedQuantity', 'returnedPostedQuantity', 'returnedUnpostedQuantity')
VOID = ('作废', '已作废', '已撤销', '已取消')


def base(connection):
    return {'ledgerId': str(connection.ledger_id), 'companyId': str(connection.company_id)}


def source_identity(connection, line, parent, source_type):
    return {**base(connection), 'sourceType': source_type, 'rawLineId': str(line.pk),
            'sourceLineId': line.source_line_id or '', 'sourceDocumentId': parent.source_document_id,
            'materialId': str(line.material_id), 'code': line.material_code, 'unit': line.unit}


def receipt_payload(rows, *, inspection, returned=None):
    totals = dict.fromkeys(QUANTITIES, ZERO)
    documents = []
    for row in rows:
        doc = row.inbound_order
        active = doc.status not in VOID
        if active:
            totals['registeredQuantity'] += row.registered_quantity
            totals['receivedQuantity'] += row.actual_quantity
            if inspection and doc.quality_checked:
                totals['inspectedQuantity'] += row.actual_quantity
                totals['acceptedQuantity'] += row.accepted_quantity or ZERO
                totals['rejectedQuantity'] += row.rejected_quantity or ZERO
            if doc.stock_posted:
                totals['postedQuantity'] += (row.accepted_quantity or ZERO) if inspection else row.actual_quantity
        documents.append({'id': str(doc.pk), 'number': doc.document_no, 'lineId': str(row.pk),
            'status': doc.status, 'active': active, 'qualityChecked': doc.quality_checked if inspection else None,
            'stockPosted': doc.stock_posted and active, 'warehouseId': str(doc.warehouse_id),
            'locationId': str(row.location_id or ''), 'batch': row.batch_no,
            'registeredQuantity': format(row.registered_quantity, '.6f'), 'receivedQuantity': format(row.actual_quantity, '.6f'),
            'acceptedQuantity': format(row.accepted_quantity, '.6f') if row.accepted_quantity is not None else None,
            'rejectedQuantity': format(row.rejected_quantity, '.6f') if row.rejected_quantity is not None else None,
            'documentDate': doc.document_date.isoformat(),
            'createdById': doc.created_by_id, 'createdByName': doc.created_by_name})
    if inspection:
        if returned is None:
            returned = PurchaseReturnLine.objects.filter(original_inbound_line__in=rows,
                purchase_return__status='已退回').values_list('quantity', 'purchase_return__return_type')
        for quantity, return_type in returned:
            key = 'returnedPostedQuantity' if return_type == '入库后退货' else 'returnedUnpostedQuantity'
            totals[key] += quantity
    return {**{key: format(value, '.6f') for key, value in totals.items()}, 'inspectionApplicable': inspection,
            'documents': sorted(documents, key=lambda x: x['lineId'])}


def inventory(connection, warehouses):
    from ....inventory.availability import available_quantity
    bound = {x.material_id: str(x.item_id) for x in connection.material_bindings.all()}
    balances = {}
    for row in InventoryBalance.objects.filter(warehouse__in=warehouses).select_related('warehouse__company', 'material', 'location'):
        key = (row.material_id, row.warehouse_id)
        total = balances.setdefault(key, [ZERO, ZERO, ZERO, ZERO, ZERO])
        total[0] += row.on_hand_quantity
        total[1] += row.locked_quantity
        total[3] += row.business_reserved_quantity
        total[4] += available_quantity(row)
    for row in InboundOrderLine.objects.filter(inbound_order__warehouse__in=warehouses,
            inbound_order__purchase_order__isnull=False, inbound_order__quality_checked=False).exclude(inbound_order__status__in=VOID).select_related('inbound_order'):
        balances.setdefault((row.material_id, row.inbound_order.warehouse_id), [ZERO, ZERO, ZERO, ZERO, ZERO])[2] += row.actual_quantity
    # Include zero positions, so depletion or revocation is never inferred from absence.
    for material in Material.objects.order_by('pk'):
        for wh in warehouses:
            total = balances.get((material.pk, wh.pk), [ZERO, ZERO, ZERO, ZERO, ZERO])
            payload = {**base(connection), 'itemId': bound.get(material.pk), 'materialId': str(material.pk),
                'code': material.code, 'unit': material.unit, 'warehouseId': str(wh.pk), 'warehouseName': wh.name,
                **dict(zip(('qualifiedOnHand', 'reservedQuantity', 'pendingInspectionQuantity', 'businessReservedQuantity', 'availableQuantity'), (format(x, '.6f') for x in total)))}
            yield f'inventory:{connection.company_id}:{material.pk}:{wh.pk}', payload


def source_lines(connection):
    for model, parent_field, kind in ((PurchaseOrderLine, 'purchase_order', 'purchase'),
            (OutsourcedOrderLine, 'outsourced_order', 'outsource'),
            (ProductionOutputLine, 'production_task', 'production'), (SalesRequestLine, 'sales_request', 'sales')):
        for line in model.objects.filter(**{f'{parent_field}__company_id': connection.company_id}).select_related(parent_field).order_by('pk'):
            yield line, getattr(line, parent_field), kind


def bindings(connection, warehouses):
    yield 'connection', {**base(connection), 'type': 'connection', 'version': connection.version,
        'companyName': connection.company.name, 'warehouseIds': [str(x.pk) for x in warehouses]}
    bound = {x.material_id: str(x.item_id) for x in connection.material_bindings.all()}
    for item in Material.objects.order_by('pk'):
        yield f'material:{item.pk}', {**base(connection), 'type': 'material', 'materialId': str(item.pk),
            'itemId': bound.get(item.pk), 'code': item.code, 'unit': item.unit}
    for line, parent, kind in source_lines(connection):
        yield f"{'issue' if kind == 'sales' else kind}:{connection.company_id}:{line.pk}", {**source_identity(connection, line, parent, kind), 'type': 'source'}
    # Published-source acknowledgement has the same identity as existing push.
    seen = set()
    for message in connection.messages.filter(kind='ack').order_by('source_key', '-revision'):
        if message.source_key not in seen:
            seen.add(message.source_key)
            yield {'kind': 'ack', 'key': message.source_key, 'revision': message.revision, 'payload': message.payload}
    for binding in connection.production_sources.select_related('connection'):
        from ..production.importer import acknowledge
        message = connection.messages.filter(kind='production_ack', source_key=str(binding.task_id)).order_by('-revision').first()
        if message:
            yield {'kind':message.kind, 'key':message.source_key, 'revision':message.revision, 'payload':message.payload}


def receipts(connection, warehouses):
    from ..finished_inbounds.facts import read_rows
    yield from read_rows(connection, warehouses)
    production = {x.production_task_id:x for x in connection.production_sources.select_related('connection') if x.production_task_id}
    for binding in production.values():
        from ..production.facts import queue
        message = queue(binding, for_delivery=False)
        yield {'kind':message.kind, 'key':message.source_key, 'revision':message.revision, 'payload':message.payload}
    from ..outbox import enqueue, common_payload
    sources = {('purchase' if x.purchase_order_id else 'outsource', x.purchase_order_id or x.outsourced_order_id): x
               for x in connection.sources.all() if x.purchase_order_id or x.outsourced_order_id}
    inbound, returned = defaultdict(list), defaultdict(list)
    for row in InboundOrderLine.objects.filter(inbound_order__company_id=connection.company_id).select_related('inbound_order'):
        for field in ('purchase_order_line', 'outsourced_order_line', 'production_output_line'):
            if getattr(row, field + '_id'):
                inbound[(field, getattr(row, field + '_id'))].append(row)
    for line_id, quantity, return_type in PurchaseReturnLine.objects.filter(purchase_return__company_id=connection.company_id,
            purchase_return__status='已退回').values_list('original_inbound_line_id', 'quantity', 'purchase_return__return_type'):
        returned[line_id].append((quantity, return_type))
    allowed = {wh.pk for wh in warehouses}
    for line, parent, kind in source_lines(connection):
        if kind == 'production' and parent.pk in production:
            continue
        if kind == 'sales':
            continue
        field = {'purchase': 'purchase_order_line', 'outsource': 'outsourced_order_line', 'production': 'production_output_line'}[kind]
        binding = sources.get((kind, parent.pk))
        rows = inbound.get((field, line.pk), [])
        if not binding:
            rows = [row for row in rows if row.inbound_order.warehouse_id in allowed]
        if binding and any(row.inbound_order.warehouse_id not in allowed for row in rows):
            # Canonical published facts must retain the same payload/version as
            # push. Do not redact their history or leak a warehouse outside scope.
            raise DomainError('已发布采购的历史收货涉及范围外仓库，请核对允许仓库绑定',
                code='WAREHOUSE_SCOPE_INVALID', status_code=409)
        payload = receipt_payload(rows, inspection=kind == 'purchase',
            returned=[value for row in rows for value in returned.get(row.pk, [])])
        identity = source_identity(connection, line, parent, kind)
        if binding:
            msg = enqueue(connection, 'receipt', line.source_line_id, {**common_payload(binding),
                'orderLineId': line.source_line_id, **payload}, for_delivery=False)
            yield {'kind': 'receipt', 'key': msg.source_key, 'revision': msg.revision,
                   'payload': msg.payload, 'source': identity}
        else:
            yield (f'{kind}:{connection.company_id}:{line.pk}', {**identity, **payload})


def issues(connection, warehouses):
    outbound = defaultdict(list)
    for row in OutboundOrderLine.objects.filter(outbound_order__warehouse__in=warehouses,
            sales_request_line__isnull=False).select_related('outbound_order'):
        outbound[row.sales_request_line_id].append(row)
    for line, parent, kind in source_lines(connection):
        if kind != 'sales':
            continue
        rows = outbound.get(line.pk, [])
        documents, total = [], ZERO
        for row in rows:
            doc = row.outbound_order
            posted = doc.stock_posted and doc.status not in VOID
            if posted:
                total += row.quantity
            documents.append({'id': str(doc.pk), 'lineId': str(row.pk), 'warehouseId': str(doc.warehouse_id),
                'quantity': format(row.quantity, '.6f'), 'stockPosted': posted, 'status': doc.status,
                'documentDate': doc.document_date.isoformat()})
        yield f'issue:{connection.company_id}:{line.pk}', {**source_identity(connection, line, parent, kind),
            'issuedQuantity': format(total, '.6f'), 'documents': sorted(documents, key=lambda x: x['lineId'])}


def return_payload(row, common):
    doc, original = row.purchase_return, row.original_inbound_line
    return {**common, 'orderLineId': original.purchase_order_line.source_line_id, 'returnLineId': str(row.pk),
        'returnId': str(doc.pk), 'returnNumber': doc.document_no, 'inboundId': str(doc.original_inbound_id),
        'inboundLineId': str(original.pk), 'outboundId': str(doc.outbound_order_id or ''), 'returnType': doc.return_type,
        'status': doc.status, 'quantity': format(row.quantity, '.6f'), 'reason': doc.note,
        'ownerName': doc.owner_name, 'createdById': doc.created_by_id, 'createdByName': doc.created_by_name}


def returns(connection, warehouses):
    from ..outbox import enqueue, common_payload
    from ..models import ProcurementOutbox, ProcurementReadFact
    allowed={warehouse.pk for warehouse in warehouses}
    for row in PurchaseReturnLine.objects.filter(purchase_return__company_id=connection.company_id).select_related('purchase_return',
            'original_inbound_line__inbound_order','original_inbound_line__purchase_order_line__purchase_order'):
        line = row.original_inbound_line.purchase_order_line
        if not line:
            continue
        identity = source_identity(connection, line, line.purchase_order, 'purchase')
        binding = connection.sources.filter(purchase_order_id=line.purchase_order_id).first()
        if row.original_inbound_line.inbound_order.warehouse_id not in allowed:
            if binding:
                raise DomainError('已发布采购的历史退货涉及范围外仓库，请核对允许仓库绑定',
                    code='WAREHOUSE_SCOPE_INVALID', status_code=409)
            continue
        if row.purchase_return.status not in ('已下推','已退回'):
            exported = ProcurementOutbox.objects.filter(connection=connection, kind='return', source_key=str(row.pk)).exists() if binding else ProcurementReadFact.objects.filter(
                connection=connection, resource='returns', source_key=f'return:{connection.company_id}:{row.pk}').exists()
            if not exported:
                continue
        payload = return_payload(row, common_payload(binding) if binding else base(connection))
        if binding:
            msg = enqueue(connection, 'return', str(row.pk), payload, for_delivery=False)
            yield {'kind': 'return', 'key': msg.source_key, 'revision': msg.revision, 'payload': msg.payload, 'source': identity}
        else:
            yield f'return:{connection.company_id}:{row.pk}', {**identity, **payload}
