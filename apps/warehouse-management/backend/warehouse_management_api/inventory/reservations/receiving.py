"""The receipt transaction reserves its new stock before exposing it to others."""
from .models import StockReservationAllocation
from .allocation import require, event
from .documents import create_documents


def reserve_received(line, balance, actor):
    source = StockReservationAllocation.objects.select_related('reservation__command').filter(transfer_line=line).first()
    if source is None:
        return
    row = source.reservation
    if row.cancel_requested:
        event(row, actor, 'receive-disposal', source, line.quantity, '需求已取消，接收为正常实物库存，不续建领用预留')
        return
    require(row.status == 'active' and row.command.status == 'confirmed' and not row.frozen_by_id,
        '采购备料预留尚未确认或正在替换', 'RESERVATION_BUSY')
    require(str(balance.warehouse.company_id) == str(row.company_id), '目标公司与预留需求公司不一致', 'COMPANY_MISMATCH')
    balance.refresh_from_db()
    require(balance.on_hand_quantity - balance.locked_quantity - balance.business_reserved_quantity >= line.quantity,
        '新接收库存不足以续建目标任务预留', 'INSUFFICIENT_STOCK')
    entry = StockReservationAllocation.objects.create(reservation=row, balance=balance, quantity=line.quantity,
        held_quantity=line.quantity, parent=source)
    balance.business_reserved_quantity += line.quantity
    balance.row_version += 1
    balance.save(update_fields=['business_reserved_quantity', 'row_version', 'updated_at'])
    event(row, actor, 'receive-reserve', entry, line.quantity)
    create_documents(row, [(entry, None)], actor)
