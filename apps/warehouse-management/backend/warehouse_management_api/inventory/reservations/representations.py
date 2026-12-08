from .models import StockReservationCommand, StockReservation, StockReservationEvent, ReservationRequisitionBinding
from ...application.errors import DomainError
from decimal import Decimal
from django.db.models import Max


def production_consumptions(reservations):
    """Return actual issues by the original procurement task and feeding line."""
    totals = {}
    bindings = ReservationRequisitionBinding.objects.filter(allocation__reservation__in=reservations).select_related(
        'requisition_line__feeding_line', 'requisition_line__requisition__production_task')
    for binding in bindings:
        line = binding.requisition_line
        feeding = line.feeding_line
        if not feeding:
            continue
        key = (line.requisition.production_task.source_document_id, feeding.source_line_id)
        if not all(key):
            continue
        totals[key] = totals.get(key, Decimal(0)) + binding.consumed_quantity
    return [{'taskId': task_id, 'feedingLineId': line_id, 'consumedQuantity': format(amount, '.6f')}
            for (task_id, line_id), amount in sorted(totals.items())]


def reservation_data(row):
    from .replacement import owner_history
    history = owner_history(row)
    allocations, documents = [], {}
    totals = {key: Decimal(0) for key in ('requestedQuantity', 'reservedQuantity', 'consumedQuantity', 'releasedQuantity', 'inTransitQuantity')}
    for entry in row.allocations.select_related('balance__warehouse', 'balance__location', 'balance__lot', 'balance__material', 'outbound_line__outbound_order', 'transfer_line__transfer_order').order_by('pk'):
        stock = entry.balance
        doc = entry.outbound_line.outbound_order if entry.outbound_line_id else entry.transfer_line.transfer_order if entry.transfer_line_id else None
        kind = 'transfer' if entry.transfer_line_id else 'outbound'
        if doc:
            documents[(kind, doc.pk)] = {'id': str(doc.pk), 'kind': kind, 'number': doc.document_no, 'status': doc.status,
                'companyId': str(doc.company_id)}
        for link in entry.requisition_bindings.select_related('requisition_line__requisition__production_task'):
            requisition = link.requisition_line.requisition
            documents[('requisition', requisition.pk)] = {'id':str(requisition.pk), 'kind':'requisition',
                'number':requisition.requisition_no, 'status':requisition.status, 'companyId':str(requisition.company_id),
                'productionTaskId':str(requisition.production_task_id), 'productionTaskNumber':requisition.production_task.task_no}
            for issue in link.requisition_line.outbound_order_lines_production_requisition_line_id.select_related('outbound_order'):
                outbound = issue.outbound_order
                documents[('outbound', outbound.pk)] = {'id':str(outbound.pk), 'kind':'outbound',
                    'number':outbound.document_no, 'status':outbound.status, 'companyId':str(outbound.company_id)}
        if entry.legacy_outbound_line_id:
            legacy = entry.legacy_outbound_line.outbound_order
            documents[('legacy-outbound', legacy.pk)] = {'id':str(legacy.pk), 'kind':'legacy-outbound', 'number':legacy.document_no, 'status':legacy.status, 'companyId':str(legacy.company_id)}
        totals['reservedQuantity'] += entry.held_quantity
        totals['releasedQuantity'] += entry.released_quantity
        if kind == 'outbound':
            totals['consumedQuantity'] += entry.consumed_quantity
        elif doc and doc.dispatched and not doc.received:
            totals['inTransitQuantity'] += entry.consumed_quantity
        allocations.append({'id': str(entry.pk), 'balanceId': str(stock.pk), 'companyId': str(stock.warehouse.company_id),
            'kind': kind, 'documentId': str(doc.pk) if doc else '', 'parentId': str(entry.parent_id) if entry.parent_id else None,
            'warehouseId': str(stock.warehouse_id), 'warehouseName': stock.warehouse.name, 'locationId': str(stock.location_id),
            'locationCode': stock.location.code, 'batchNo': stock.lot.batch_no, 'materialId': str(stock.material_id), 'unit': stock.material.unit,
            'quantity': format(entry.quantity, '.6f'), 'remainingQuantity': format(entry.remaining, '.6f'), 'heldQuantity': format(entry.held_quantity, '.6f'),
            'consumedQuantity': format(entry.consumed_quantity, '.6f'), 'releasedQuantity': format(entry.released_quantity, '.6f')})
    owner_spec = next((owner for owner in row.command.payload.get('owners', []) if owner.get('ownerKey') == row.owner_key), {})
    totals['requestedQuantity'] = sum((Decimal(item['quantity']) for item in owner_spec.get('items', [])), Decimal(0))
    for previous in history:
        for entry in previous.allocations.filter(transfer_line__isnull=True):
            totals['consumedQuantity'] += entry.consumed_quantity
    revision = StockReservationEvent.objects.filter(reservation__in=history | StockReservation.objects.filter(pk=row.pk)).aggregate(value=Max('pk'))['value']
    production_consumed = sum((x.consumed_quantity for x in ReservationRequisitionBinding.objects.filter(allocation__reservation__in=history | StockReservation.objects.filter(pk=row.pk))), Decimal(0))
    return {**{key: format(value, '.6f') for key, value in totals.items()},
        'factRevision': str(revision or 0),
        'productionConsumptions':production_consumptions(history | StockReservation.objects.filter(pk=row.pk)),
        'purpose':row.purpose, 'legacyConsumedQuantity':format(totals['consumedQuantity']-production_consumed, '.6f'),
        'linkState':('linked' if any(key[0] == 'requisition' for key in documents) else 'awaiting-production') if row.purpose == 'production' else 'direct',
        'id': str(row.pk), 'ownerKey': row.owner_key, 'ledgerId': str(row.ledger_id), 'companyId': str(row.company_id),
        'taskId': str(row.task_id), 'taskNumber': row.task_number, 'productId': str(row.product_id), 'splitKey': row.split_key,
        'version': str(row.revision), 'status': row.status, 'cancelRequested': row.cancel_requested,
        'frozenByCommandId': str(row.frozen_by_id) if row.frozen_by_id else None,
        'sourceSignature': row.source_signature, 'scopeSignature': row.command.payload.get('scopeSignature', ''),
        'allocations': allocations, 'documents': list(documents.values())}


def command_data(command):
    if 'groupKeys' in command.result:
        children = {str(row.pk): row for row in StockReservationCommand.objects.filter(pk__in=command.result['groupKeys'])}
        return {'key': str(command.pk), 'ledgerId': str(command.ledger_id), 'companyId': str(command.payload.get('companyId', '')),
            'status': command.status, 'owners': [], 'groups': [command_data(children[key]) for key in command.result['groupKeys']]}
    rows = (StockReservation.objects.filter(pk__in=command.result['ownerIds'])
        if 'ownerIds' in command.result else command.reservations.all())
    return {'key': str(command.pk), 'ledgerId': str(command.ledger_id), 'companyId': str(command.payload.get('companyId', '')), 'status': command.status,
        'owners': [reservation_data(row) for row in rows.order_by('pk')]}


def command_status(key, ledger_id):
    from ...application.contracts import command_key
    key = command_key(key)
    row = StockReservationCommand.objects.filter(pk=key, ledger_id=ledger_id).first()
    if not row:
        raise DomainError('预留命令不存在', code='NOT_FOUND', status_code=404)
    return command_data(row)
