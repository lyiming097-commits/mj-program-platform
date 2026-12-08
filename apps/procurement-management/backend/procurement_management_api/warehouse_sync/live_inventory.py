"""Publish global warehouse facts; ledger IDs identify demands, never stock scope."""
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from ..catalogs.models import Item
from ..inventory.models import WarehouseInventoryFact, WarehouseMaterialThreshold, InventoryReservation, InventoryTransferRequest
from ..inventory.warehouse_plans import lock_items, link_legacy_plans
from ..shared.errors import require
from .summary_reader import read_summary
from .models import WarehouseObjectBinding
from .material_thresholds import apply_material_thresholds
from .inventory_preparation import (prepare_inventory_read, item_map, scope, required_locks, InventoryPreparationChanged)

ACTOR = 'service:procurement-warehouse-summary'


def read_inventory(ledger_id, item_ids, *, client=None):
    item_ids = list(item_ids)
    read = read_summary(item_ids, client=client)
    by_code = {row['code']: row for row in read['rows']}
    bindings = {}
    for external_id, target_id in WarehouseObjectBinding.objects.filter(kind='material',
            external_id__in=[row['materialId'] for row in read['rows'] if row.get('matched')]
            ).values_list('external_id', 'target_id'):
        bindings.setdefault(str(external_id), set()).add(str(target_id))
    for item in Item.objects.filter(pk__in=item_ids):
        row = by_code.get(item.code, {})
        require(row.get('matched'), f'{item.code} 在仓储物料档案中不存在，无法计算采购缺口', code='WAREHOUSE_MATERIAL_UNBOUND', status=409)
        require(item.enabled and row['unit'] == item.unit, f'{item.code} 的仓储单位与采购单位不一致', code='WAREHOUSE_MATERIAL_UNIT_CONFLICT', status=409)
        require(not (bindings.get(str(row['materialId']), set()) - {str(item.pk)}),
                f'{item.code} 的历史物料映射与编码单位匹配冲突，请核对', code='WAREHOUSE_MATERIAL_BINDING_CONFLICT', status=409)
    return read


def apply_inventory_read(read, *, prepared=None, extra_item_locks=()):
    # Each failed revalidation rolls back its own savepoint before preparing
    # again. Callers may wrap publication and this operation in one transaction.
    for attempt in range(3):
        prepared = prepared or prepare_inventory_read(read)
        if extra_item_locks:
            prepared = {**prepared, 'itemLocks': prepared['itemLocks'] | set(extra_item_locks)}
        try:
            with transaction.atomic():
                return _apply_inventory_read(read, prepared)
        except InventoryPreparationChanged:
            prepared = None
            if attempt == 2:
                require(False, '物料或库存正在更新，请重新计算', code='WAREHOUSE_STOCK_CHANGED', status=409)


def _apply_inventory_read(read, prepared):
    matched = [row for row in read['rows'] if row.get('matched')]
    lock_items(prepared['itemLocks'])
    items = item_map(read)
    if {k:v.pk for k,v in items.items()} != {k:v.pk for k,v in prepared['items'].items()}:
        raise InventoryPreparationChanged()
    # All writers keep Item -> threshold -> fact order. Lock compact rows for
    # revalidation; timestamps may advance concurrently but content cannot be
    # applied without first protecting the relevant Item identities.
    thresholds = list(scope(WarehouseMaterialThreshold, read).select_for_update(no_key=True).order_by('pk').values(
        'material_external_id','item_id','item_code','unit','safety_quantity','is_current','as_of'))
    cached = {(f.company_external_id, f.warehouse_external_id, f.material_external_id): f
        for f in scope(WarehouseInventoryFact, read).select_for_update(no_key=True).order_by('pk')}
    facts_before = [{k:getattr(f,k) for k in ('company_external_id','warehouse_external_id','material_external_id',
        'item_id','item_code','content_signature','is_current')} for f in cached.values()]
    if not required_locks(read, items, thresholds, facts_before, prepared['digests']) <= prepared['itemLocks']:
        raise InventoryPreparationChanged()
    observed = parse_datetime(read['checkedAt'])
    require(observed and observed.tzinfo, '仓储读取时间无效', code='WAREHOUSE_INVALID_RESPONSE', status=502)
    apply_material_thresholds(read, items, observed, locked=thresholds)
    facts, identities, changed_rows, unchanged = [], set(), [], []
    updated_at = timezone.now()
    for row in matched:
        item = items.get((row['code'], row['unit']))
        for position in row['positions']:
            identity = {'company_external_id': str(position['companyId']), 'warehouse_external_id': str(position['warehouseId']), 'material_external_id': str(row['materialId'])}
            digest = prepared['digests'][(str(position['companyId']),str(position['warehouseId']),str(row['materialId']))]
            values = {'company_name': position['companyName'], 'warehouse_name': position['warehouseName'],
                'item_id': item.pk if item else None, 'item_code': row['code'], 'item_name': row['name'], 'unit': row['unit'],
                'qualified_on_hand': position['qualifiedOnHand'], 'reserved_quantity': position['reservedQuantity'],
                'business_reserved_quantity': position.get('businessReservedQuantity', '0'),
                'available_quantity': position['availableQuantity'],
                'pending_inspection_quantity': position['pendingInspectionQuantity'], 'allocatable': position['allocatable'],
                'as_of': observed, 'is_current': True, 'content_signature': digest}
            fact, created = cached.get(tuple(identity.values())), False
            if fact is None:
                # The unique physical-position constraint still arbitrates new-row races.
                fact, created = WarehouseInventoryFact.objects.select_for_update(no_key=True).get_or_create(
                    **identity, defaults={**values, 'created_by_user_id': ACTOR})
            require(fact.as_of <= observed, '仓储库存已有更新读取，请重新计算', code='WAREHOUSE_STOCK_CHANGED', status=409)
            if not created:
                reassigned = fact.item_id != (item.pk if item else None) or fact.unit != row['unit'] or fact.item_code != row['code']
                active = reassigned and (InventoryReservation.objects.filter(warehouse_fact=fact, status='planned').exists() or InventoryTransferRequest.objects.filter(warehouse_fact=fact, status='planned').exists())
                require(not (reassigned and active), f"{row['code']} 的仓储物料关联已变更且存在有效库存计划，请核对历史计划", code='WAREHOUSE_MATERIAL_BINDING_CONFLICT', status=409)
                changed = fact.content_signature != digest or not fact.is_current or fact.item_id != (item.pk if item else None)
                for key, value in values.items():
                    setattr(fact, key, value)
                fact.row_version += int(changed)
                fact.updated_at = updated_at
                if changed:
                    changed_rows.append(fact)
                else:
                    unchanged.append(fact.pk)
            facts.append(fact)
            identities.add(fact.pk)
    if changed_rows:
        WarehouseInventoryFact.objects.bulk_update(changed_rows,
            ['company_name', 'warehouse_name', 'item', 'item_code', 'item_name', 'unit',
             'qualified_on_hand', 'reserved_quantity', 'business_reserved_quantity', 'available_quantity',
             'pending_inspection_quantity', 'allocatable', 'as_of', 'is_current', 'content_signature',
             'row_version', 'updated_at'], batch_size=1000)
    if unchanged:
        WarehouseInventoryFact.objects.filter(pk__in=unchanged).update(as_of=observed, updated_at=updated_at)
    stale = WarehouseInventoryFact.objects.all() if read['full'] else WarehouseInventoryFact.objects.filter(item_code__in=[row['code'] for row in read['rows']])
    require(not stale.exclude(pk__in=identities).filter(as_of__gt=observed).exists(), '仓储库存已有更新读取，请重试', code='WAREHOUSE_STOCK_CHANGED', status=409)
    stale.exclude(pk__in=identities).filter(is_current=True).update(is_current=False)
    link_legacy_plans(facts)
    read['factIds'] = identities
    read['warehouseIds'] = {fact.warehouse_external_id for fact in facts}
    return facts
