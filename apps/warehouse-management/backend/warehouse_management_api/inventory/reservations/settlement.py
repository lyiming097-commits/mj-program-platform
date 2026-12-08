"""Settle prepared changes atomically, preserving an old plan until confirmation."""
from django.db import transaction

from ..locking import lock_command
from ..models import InventoryBalance
from ...application.contracts import command_key
from ...operations.models import OutboundOrderEvent, TransferOrderEvent
from ...application.common import record_event
from .models import StockReservationCommand
from .allocation import require, connection_scope, change_hold, event
from .representations import command_data


def cancel_documents(row, actor):
    from .readiness import document_allocations
    docs = {}
    for entry in row.allocations.select_related('outbound_line__outbound_order', 'transfer_line__transfer_order'):
        doc = entry.outbound_line.outbound_order if entry.outbound_line_id else entry.transfer_line.transfer_order if entry.transfer_line_id else None
        if doc is not None:
            docs[(doc._meta.model_name, doc.pk)] = doc
    for doc in docs.values():
        if getattr(doc, 'stock_posted', False) or getattr(doc, 'dispatched', False):
            continue
        before = doc.status
        doc.status = '已取消'
        doc.save(update_fields=['status', 'updated_at'])
        model, relation = (OutboundOrderEvent, 'outbound_order') if doc._meta.model_name == 'outboundorder' else (TransferOrderEvent, 'transfer_order')
        record_event(model, relation, doc, actor, '采购备料计划已取消或被新版本替换，未记账占用已释放', before=before, after=doc.status)


def release(row, balances, actor, kind):
    for entry in row.allocations.order_by('balance_id', 'pk'):
        from .production import release_bindings
        release_bindings(entry)
        entry.balance = balances[entry.balance_id]
        change_hold(entry, 0)
        quantity = entry.remaining
        entry.released_quantity += quantity
        entry.save(update_fields=['released_quantity'])
        if quantity:
            event(row, actor, kind, entry, quantity)
    cancel_documents(row, actor)


@transaction.atomic
def settle_command(key, *, ledger_id, actor, confirm):
    from .commands import lock_documents, lock_balances, lock_companies, reservation_companies
    key = command_key(key)
    lock_command('stock_reservation', key)
    command = StockReservationCommand.objects.filter(pk=key, ledger_id=ledger_id).first()
    require(command is not None, '预留命令不存在', 'NOT_FOUND')
    desired = 'confirmed' if confirm else 'cancelled'
    if command.status == desired:
        return command_data(command)
    require(command.status == 'prepared', '预留命令已经完成，不能反向覆盖', 'COMMAND_STATE_CONFLICT')
    if confirm:
        connection_scope(command.ledger_id, command.payload['companyId'], command.payload['scopeSignature'])
    rows = list(command.reservations.order_by('owner_key'))
    old_rows = list(command.frozen_reservations.order_by('owner_key'))
    lock_companies(reservation_companies(rows + old_rows), active=confirm)
    for row in rows:
        lock_command('stock_reservation_owner', f'{row.ledger_id}:{row.owner_key}')
    lock_documents(rows + old_rows)
    ids = [entry.balance_id for row in rows + old_rows for entry in row.allocations.all()]
    balances = lock_balances(InventoryBalance.objects.filter(pk__in=ids))
    if confirm:
        for row in old_rows:
            release(row, balances, actor, 'replace-release')
            row.status = 'replaced'
        for row in rows:
            for entry in row.allocations.order_by('balance_id', 'pk'):
                entry.balance = balances[entry.balance_id]
                change_hold(entry, entry.remaining)
                event(row, actor, 'confirm', entry, entry.remaining)
            row.status = 'active'
    else:
        for row in rows:
            release(row, balances, actor, 'cancel-prepare')
            row.status = 'cancelled'
    for row in old_rows:
        row.frozen_by = None
        row.save(update_fields=['frozen_by', 'status', 'updated_at'])
    for row in rows:
        row.save(update_fields=['status', 'updated_at'])
    command.status = desired
    command.save(update_fields=['status', 'updated_at'])
    return command_data(command)
