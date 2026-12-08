"""Split/cancel real unposted documents without changing their total reservation."""
import json
from decimal import Decimal
from django.db import transaction

from ..models import InventoryBalance
from ..locking import lock_command
from ...application.common import get_object, check_version, record_event, creator
from ...application.contracts import command_key, signature, parse_decimal, document_no
from ...companies.scope import validate_payload_company
from ...operations.models import OutboundOrder, OutboundOrderLine, OutboundOrderEvent, TransferOrder, TransferOrderEvent
from .models import StockReservationAllocation
from .allocation import require, change_hold, event
from .readiness import require_ready, document_allocations


def replay(doc, payload, actor, kind, model):
    key = command_key(payload.get('key'))
    lock_command('reservation_document', key)
    digest = signature({'kind': kind, 'document': doc.pk, 'payload': payload,
        'user': actor.user_id, 'actor': actor.actor_user_id})
    previous = model.objects.filter(command_token=key).first()
    require(not previous or previous.command_signature == digest, '同一令牌已用于其他单据或内容', 'IDEMPOTENCY_CONFLICT')
    return key, digest, previous


def unposted(doc, payload):
    validate_payload_company(payload, doc, required=True)
    check_version(doc, payload.get('version'))
    require(not getattr(doc, 'stock_posted', False) and not getattr(doc, 'dispatched', False),
        '已记账部分不可改写或撤回，退回须走真实退料／退库', 'POSTED_DOCUMENT_IMMUTABLE')
    require(doc.status != '已取消', '单据已取消', 'INVALID_STATE')
    require_ready(doc)


@transaction.atomic
def split_issue(doc_id, payload, *, actor):
    doc = get_object(OutboundOrder, doc_id, lock=True)
    key, digest, previous = replay(doc, payload, actor, 'split', OutboundOrderEvent)
    if previous:
        return [doc, OutboundOrder.objects.get(pk=json.loads(previous.text)['newDocumentId'])]
    unposted(doc, payload)
    before = doc.status
    entries = list(document_allocations(doc))
    require(entries and len(entries) == doc.lines.count(), '仅采购备料预留领用单支持按未记账数量拆分', 'RESERVATION_REQUIRED')
    rows = payload.get('lines')
    require(isinstance(rows, list) and bool(rows) and len(rows) <= 2000, '请选择拆出明细')
    selected = {str(row.get('id')): parse_decimal(row.get('quantity')) for row in rows}
    require(len(selected) == len(rows), '拆分行不能重复')
    lines = list(doc.lines.order_by('line_no', 'pk'))
    require(set(selected) <= {str(line.pk) for line in lines}, '拆分行不属于原单', 'SOURCE_LINE_MISMATCH')
    quantity = sum(selected.values(), Decimal(0))
    require(0 < quantity < doc.total_quantity and all(value > 0 for value in selected.values()), '须拆出部分正数量，并为原单保留剩余明细')
    require(all(selected.get(str(line.pk), 0) <= line.quantity for line in lines), '拆分数量超过未记账数量')
    new_doc = OutboundOrder.objects.create(company=doc.company, warehouse=doc.warehouse, document_no=document_no('CK'),
        outbound_type=doc.outbound_type, source_valid=doc.source_valid, source_display=doc.source_display,
        source_document_id=doc.source_document_id, task_no=doc.task_no, document_date=doc.document_date,
        target_name=doc.target_name, receiver_name=doc.receiver_name, note=doc.note, status='待审核',
        total_quantity=quantity, **creator(actor))
    by_line = {entry.outbound_line_id: entry for entry in entries}
    new_count = 0
    for line in lines:
        take = selected.get(str(line.pk), Decimal(0))
        if not take:
            continue
        entry = by_line[line.pk]
        require(entry.held_quantity == line.quantity and not entry.consumed_quantity and not entry.released_quantity,
            '明细占用已变化，请刷新后核对', 'RESERVATION_MISMATCH')
        new_count += 1
        if take == line.quantity:
            line.outbound_order, line.line_no = new_doc, new_count
            line.save(update_fields=['outbound_order', 'line_no', 'updated_at'])
        else:
            values = {field.attname: getattr(line, field.attname) for field in line._meta.concrete_fields
                if field.name not in ('id', 'created_at', 'updated_at', 'outbound_order', 'line_no', 'quantity')}
            new_line = OutboundOrderLine.objects.create(outbound_order=new_doc, line_no=new_count, quantity=take, **values)
            line.quantity -= take
            line.save(update_fields=['quantity', 'updated_at'])
            entry.quantity -= take
            entry.held_quantity -= take
            entry.save(update_fields=['quantity', 'held_quantity'])
            StockReservationAllocation.objects.create(reservation=entry.reservation, balance_id=entry.balance_id,
                parent=entry.parent, outbound_line=new_line, quantity=take, held_quantity=take)
        event(entry.reservation, actor, 'split', entry, take, f'{doc.document_no} → {new_doc.document_no}')
    doc.total_quantity -= quantity
    doc.item_count, new_doc.item_count = doc.lines.count(), new_count
    doc.status, doc.prepared = '待审核', False
    doc.save(update_fields=['total_quantity', 'item_count', 'status', 'prepared', 'updated_at'])
    new_doc.save(update_fields=['item_count', 'updated_at'])
    OutboundOrderEvent.objects.create(outbound_order=doc, event_type='reservation-split', command_token=key,
        command_signature=digest, text=json.dumps({'newDocumentId': str(new_doc.pk)}), occurred_at=doc.updated_at,
        from_status=before, to_status='待审核', **actor.audit_fields())
    record_event(OutboundOrderEvent, 'outbound_order', new_doc, actor, f'从 {doc.document_no} 拆分，须重新审核，未重复预留', after='待审核')
    return [doc, new_doc]


@transaction.atomic
def cancel_document(model, doc_id, payload, *, actor):
    doc = get_object(model, doc_id, lock=True)
    model_event, relation = (OutboundOrderEvent, 'outbound_order') if model is OutboundOrder else (TransferOrderEvent, 'transfer_order')
    key, digest, previous = replay(doc, payload, actor, 'cancel', model_event)
    if previous:
        return doc
    unposted(doc, payload)
    entries = list(document_allocations(doc))
    require(bool(entries), '仅采购备料预留单支持此取消动作', 'RESERVATION_REQUIRED')
    balances = {row.pk: row for row in InventoryBalance.objects.select_for_update(of=('self',)).filter(
        pk__in=[entry.balance_id for entry in entries]).order_by('pk')}
    for entry in entries:
        entry.balance = balances[entry.balance_id]
        change_hold(entry, 0)
        remaining = entry.remaining
        entry.released_quantity += remaining
        entry.save(update_fields=['released_quantity'])
        event(entry.reservation, actor, 'document-release', entry, remaining, payload.get('reason', '取消未记账单据'))
    before, doc.status = doc.status, '已取消'
    doc.save(update_fields=['status', 'updated_at'])
    model_event.objects.create(**{relation: doc}, event_type='reservation-cancel', command_token=key,
        command_signature=digest, text=payload.get('reason', '') or '取消采购备料单，释放未消费预留，不改变实物库存',
        occurred_at=doc.updated_at, from_status=before, to_status=doc.status, **actor.audit_fields())
    return doc
