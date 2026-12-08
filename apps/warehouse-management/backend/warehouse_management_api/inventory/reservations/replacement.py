"""Stable-owner revisions and immutable consumption across plan replacements."""
from collections import defaultdict
from decimal import Decimal

from django.db.models import Max

from .allocation import require
from .models import StockReservation, StockReservationAllocation


def owner_history(row):
    return StockReservation.objects.filter(ledger_id=row.ledger_id, owner_key=row.owner_key,
        revision__lt=row.revision, command__status='confirmed')


def current_owner(ledger_id, owner_key):
    # A compensated prepare is audit history, not the effective plan/version.
    return StockReservation.objects.filter(ledger_id=ledger_id, owner_key=owner_key).exclude(
        command__status='cancelled').order_by('-revision').first()


def next_revision(ledger_id, owner_key):
    latest = StockReservation.objects.filter(ledger_id=ledger_id, owner_key=owner_key).aggregate(value=Max('revision'))['value']
    return (latest or 0) + 1


def remaining_specs(old, owner, specs, company_id):
    if old is None:
        return specs
    require(str(old.company_id) == str(company_id) and str(old.task_id) == str(owner.get('taskId'))
        and str(old.product_id) == str(owner.get('productId')) and old.split_key == owner.get('splitKey', ''),
        '稳定预留依据不能改绑公司、任务、产品或拆单项', 'OWNER_MISMATCH')
    history = owner_history(old) | StockReservation.objects.filter(pk=old.pk)
    allocations = StockReservationAllocation.objects.filter(reservation__in=history)
    require(not allocations.filter(transfer_line__transfer_order__dispatched=True,
        transfer_line__transfer_order__received=False).exists(),
        '存在在途调拨，不能替换发出事实；请显式取消剩余需求', 'EXECUTION_LOCKED')
    consumed, requested = defaultdict(Decimal), defaultdict(Decimal)
    for entry in allocations.filter(transfer_line__isnull=True).select_related('balance'):
        consumed[str(entry.balance.material_id)] += entry.consumed_quantity
    for item, quantity, _, _ in specs:
        requested[str(item['materialId'])] += quantity
    require(all(requested[material] >= quantity for material, quantity in consumed.items()),
        '新需求不能低于已实际领用数量，也不能删除已领用物料', 'BELOW_CONSUMED_QUANTITY')
    remaining = []
    for item, quantity, warehouses, target in specs:
        material = str(item['materialId'])
        used = min(quantity, consumed[material])
        consumed[material] -= used
        if quantity > used:
            remaining.append((item, quantity - used, warehouses, target))
    return remaining
