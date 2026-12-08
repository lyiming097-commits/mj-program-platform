"""All procurement ledgers share the same physical stock budget and locks."""
from decimal import Decimal
from django.db.models import Sum, Count
from ..catalogs.models import Item
from ..shared.errors import require
from ..shared.serializers import record
from .models import InventoryReservation, InventoryTransferRequest, InventorySnapshot, WarehouseInventoryFact


def lock_items(item_ids):
    # Every writer takes business ledger/task locks first, then global item order.
    return list(Item.objects.select_for_update(no_key=True).filter(pk__in=item_ids).order_by('pk').values_list('pk', flat=True))


def link_legacy_plans(facts):
    from ..warehouse_sync.models import WarehouseSyncBinding
    if not InventoryReservation.objects.filter(warehouse_fact__isnull=True, status='planned').exists() and not InventoryTransferRequest.objects.filter(warehouse_fact__isnull=True, status='planned').exists():
        return
    for fact in facts:
        if not fact.item_id:
            continue
        old = InventorySnapshot.objects.filter(source_app='warehouse-management', item_id=fact.item_id,
            warehouse_external_id=fact.warehouse_external_id)
        wrong = WarehouseSyncBinding.objects.exclude(company_id=fact.company_external_id).values_list('ledger_id', flat=True)
        old = old.exclude(ledger_id__in=wrong)
        candidates = InventoryReservation.objects.filter(inventory_snapshot__in=old, warehouse_fact__isnull=True, status='planned')
        for group in candidates.values('disposition_id').annotate(n=Count('pk')):
            # Ambiguous duplicate historical plans require human reconciliation.
            if group['n'] == 1 and not InventoryReservation.objects.filter(disposition_id=group['disposition_id'], warehouse_fact=fact, status='planned').exists():
                candidates.filter(disposition_id=group['disposition_id']).update(warehouse_fact=fact)
        InventoryTransferRequest.objects.filter(source_snapshot__in=old, warehouse_fact__isnull=True, status='planned').update(warehouse_fact=fact)


def unresolved_items(item_ids):
    reservations = InventoryReservation.objects.filter(warehouse_fact__isnull=True, status='planned', inventory_snapshot__item_id__in=item_ids)
    transfers = InventoryTransferRequest.objects.filter(warehouse_fact__isnull=True, status='planned', source_snapshot__item_id__in=item_ids)
    return set(reservations.values_list('inventory_snapshot__item_id', flat=True)) | set(transfers.values_list('source_snapshot__item_id', flat=True))


def require_resolved(item_ids):
    unresolved = unresolved_items(item_ids)
    codes = '、'.join(Item.objects.filter(pk__in=unresolved).values_list('code', flat=True))
    require(not unresolved, f'{codes} 存在无法关联真实仓储的历史库存计划，请先核对并释放或修复历史计划', code='WAREHOUSE_LEGACY_PLAN_UNRESOLVED', status=409)


def planned(fact, *, exclude_disposition=None):
    reserves = InventoryReservation.objects.filter(warehouse_fact=fact, status='planned', warehouse_reservation__isnull=True)
    transfers = InventoryTransferRequest.objects.filter(warehouse_fact=fact, status='planned', warehouse_reservation__isnull=True)
    if exclude_disposition:
        reserves = reserves.exclude(disposition=exclude_disposition)
        transfers = transfers.exclude(disposition=exclude_disposition)
    return (reserves.aggregate(v=Sum('quantity'))['v'] or Decimal(0)) + (transfers.aggregate(v=Sum('quantity'))['v'] or Decimal(0))


def find_stock(pk):
    fact = WarehouseInventoryFact.objects.filter(pk=pk).first()
    require(fact, '库存来源已过期，请刷新并选择全公司仓储库存', code='SNAPSHOT_STALE', status=409)
    return fact


def planned_by_fact(fact_ids):
    """Read all local holds together; warehouse-backed holds are already deducted."""
    result = {}
    for model in (InventoryReservation, InventoryTransferRequest):
        rows = model.objects.filter(warehouse_fact_id__in=fact_ids, status='planned',
                                    warehouse_reservation__isnull=True)
        for row in rows.values('warehouse_fact_id').annotate(quantity_total=Sum('quantity')):
            key = row['warehouse_fact_id']
            result[key] = result.get(key, Decimal(0)) + row['quantity_total']
    return result


def stock_record(fact, *, planned_quantity=None):
    used = planned(fact) if planned_quantity is None else planned_quantity
    from .queries import available
    quantity = available(fact)
    return {**record(fact, exclude=('updated_at', 'created_at', 'as_of')), 'ledgerId': None, 'sourceApp': 'warehouse-management', 'sourceRevision': fact.row_version,
            'scope': 'all-companies', 'availableQuantity': str(quantity), 'plannedQuantity': str(used), 'freeQuantity': str(max(Decimal(0), quantity-used))}
