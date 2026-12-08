"""Only a genuine, confirmed document-line association may spend its hold."""
from decimal import Decimal
from django.db.models import F

from ..availability import available_quantity, usable
from ...application.errors import DomainError
from .models import StockReservationAllocation


def document_allocations(doc):
    if hasattr(doc, '_reservation_allocations'):
        return doc._reservation_allocations
    if doc._meta.model_name == 'productionrequisition':
        return StockReservationAllocation.objects.filter(
            requisition_bindings__requisition_line__requisition=doc,
            requisition_bindings__quantity__gt=F('requisition_bindings__consumed_quantity') + F('requisition_bindings__released_quantity')
        ).select_related('reservation__command').distinct()
    if doc._meta.model_name == 'outboundorder' and doc.production_requisition_id:
        return document_allocations(doc.production_requisition)
    relation = {'outboundorder': 'outbound_line__outbound_order',
        'transferorder': 'transfer_line__transfer_order'}.get(doc._meta.model_name)
    return (StockReservationAllocation.objects.filter(**{relation: doc}).select_related('reservation__command')
        if relation else StockReservationAllocation.objects.none())


def disabled_reason(doc):
    for entry in document_allocations(doc):
        row = entry.reservation
        if row.frozen_by_id:
            return '采购正在替换备料计划，原预留保留；确认完成前不能办理'
        if row.command.status != 'confirmed' or row.status == 'prepared':
            return '采购与仓储尚未完成双方确认，请等待或查询原命令结果'
        # An in-transit cancellation still has to be received as physical stock.
        if row.cancel_requested and getattr(doc, 'dispatched', False):
            continue
        if row.status != 'active' or row.cancel_requested:
            return '采购备料需求已取消或失效，不能继续领用'
    return ''


def require_ready(doc):
    reason = disabled_reason(doc)
    if reason:
        raise DomainError(reason, code='RESERVATION_BUSY', status_code=409)


def editable_actions(doc):
    if (getattr(doc, 'stock_posted', False) or getattr(doc, 'dispatched', False)
            or doc.status == '已取消' or disabled_reason(doc)):
        return []
    if not list(document_allocations(doc)):
        return []
    return ['split-reservation', 'cancel-reservation'] if doc._meta.model_name == 'outboundorder' else ['cancel-reservation']


def document_facts(doc):
    entries = list(document_allocations(doc))
    if not entries:
        return {}
    return {'reservationBasis': [
        {'allocationId': str(entry.pk), 'reservationId': str(entry.reservation_id),
         'ownerKey': entry.reservation.owner_key, 'taskId': str(entry.reservation.task_id),
         'taskNumber': entry.reservation.task_number, 'status': entry.reservation.status,
         'heldQuantity': format(entry.held_quantity, '.6f'),
         'consumedQuantity': format(entry.consumed_quantity, '.6f'),
         'releasedQuantity': format(entry.released_quantity, '.6f')}
        for entry in entries]}


def allocation_for_line(line):
    if hasattr(line, '_reservation_allocation'):
        return line._reservation_allocation
    field = {'outboundorderline': 'outbound_line', 'transferorderline': 'transfer_line'}.get(line._meta.model_name)
    return StockReservationAllocation.objects.select_related('reservation__command').filter(**{field: line}).first() if field else None


def own_credit(line):
    if getattr(line, 'production_requisition_line_id', None):
        from .production import credit
        return credit(line.production_requisition_line)
    entry = allocation_for_line(line)
    if entry is None:
        return Decimal('0')
    doc = line.outbound_order if entry.outbound_line_id else line.transfer_order
    require_ready(doc)
    return entry.held_quantity


def spendable(balance, line):
    return available_quantity(balance) + own_credit(line) if usable(balance) else Decimal('0')


def consume(balance, source_line, quantity, actor):
    """Caller holds the balance lock and validates the real posting source first."""
    if getattr(source_line, 'production_requisition_line_id', None):
        from .production import consume_issue
        return consume_issue(balance, source_line, quantity, actor)
    entry = allocation_for_line(source_line) if source_line is not None else None
    if entry is None:
        return Decimal('0')
    doc = source_line.outbound_order if entry.outbound_line_id else source_line.transfer_order
    require_ready(doc)
    if entry.balance_id != balance.pk or quantity > entry.held_quantity:
        raise DomainError('单据与预留库存不一致或预留不足', code='RESERVATION_MISMATCH', status_code=409)
    entry.held_quantity -= quantity
    entry.consumed_quantity += quantity
    entry.save(update_fields=['held_quantity', 'consumed_quantity'])
    from .allocation import event
    event(entry.reservation, actor, 'consume', entry, quantity)
    return quantity
