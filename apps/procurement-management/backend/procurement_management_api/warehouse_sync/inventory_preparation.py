"""Prepare stock differences before Item locks; revalidate after taking locks."""
from decimal import Decimal
from types import SimpleNamespace
from django.db.models import Q
from ..catalogs.models import Item
from ..inventory.models import WarehouseInventoryFact, WarehouseMaterialThreshold, InventoryReservation, InventoryTransferRequest
from ..shared.services import signature


class InventoryPreparationChanged(Exception):
    """A concurrent writer enlarged the required lock set; retry the savepoint."""


def item_map(read):
    query = Item.objects.all()
    if not read['full']:
        query = query.filter(code__in=[r['code'] for r in read['rows'] if r.get('matched')])
    return {(code, unit): SimpleNamespace(pk=pk, code=code, unit=unit)
            for pk, code, unit in query.order_by('pk').values_list('pk', 'code', 'unit')}


def scope(model, read):
    if read['full']:
        return model.objects.all()
    return model.objects.filter(Q(item_code__in=[r['code'] for r in read['rows']]) |
        Q(material_external_id__in=[r['materialId'] for r in read['rows'] if r.get('matched')]))


def required_locks(read, items, thresholds, facts, digests):
    """Timestamp-only observations need fact/threshold locks, never all Items."""
    needed, desired_thresholds, desired_facts = set(), set(), set()
    by_material = {r['material_external_id']: r for r in thresholds}
    by_position = {(r['company_external_id'], r['warehouse_external_id'], r['material_external_id']): r for r in facts}
    for row in read['rows']:
        if not row.get('matched'):
            continue
        item = items.get((row['code'], row['unit']))
        item_id = item.pk if item else None
        desired_thresholds.add(row['materialId'])
        old = by_material.get(row['materialId'])
        if old is None or (old['item_id'], old['item_code'], old['unit'], old['safety_quantity'], old['is_current']) != (
                item_id, row['code'], row['unit'], Decimal(row['safetyQuantity']), True):
            needed.update(v for v in (item_id, old['item_id'] if old else None) if v)
        for position in row['positions']:
            key = (str(position['companyId']), str(position['warehouseId']), str(row['materialId']))
            desired_facts.add(key)
            old = by_position.get(key)
            if old is None or not old['is_current'] or old['item_id'] != item_id or old['content_signature'] != digests[key]:
                needed.update(v for v in (item_id, old['item_id'] if old else None) if v)
    codes = {row['code'] for row in read['rows']}
    for row in thresholds:
        if row['is_current'] and row['material_external_id'] not in desired_thresholds and (read['full'] or row['item_code'] in codes):
            if row['item_id']:
                needed.add(row['item_id'])
    for row in facts:
        key = (row['company_external_id'], row['warehouse_external_id'], row['material_external_id'])
        if row['is_current'] and key not in desired_facts and (read['full'] or row['item_code'] in codes):
            if row['item_id']:
                needed.add(row['item_id'])
    # Legacy linking modifies inventory plans and therefore uses the same Item
    # mutex even if the physical stock itself did not change.
    item_ids = {i.pk for i in items.values()}
    for model, field in ((InventoryReservation, 'inventory_snapshot__item_id'),
                         (InventoryTransferRequest, 'source_snapshot__item_id')):
        legacy = model.objects.filter(warehouse_fact__isnull=True, status='planned')
        if legacy.exists():
            needed.update(v for v in legacy.values_list(field, flat=True) if v in item_ids)
    return needed


def prepare_inventory_read(read):
    items = item_map(read)
    thresholds = list(scope(WarehouseMaterialThreshold, read).order_by().values(
        'material_external_id', 'item_id', 'item_code', 'unit', 'safety_quantity', 'is_current'))
    facts = list(scope(WarehouseInventoryFact, read).order_by().values(
        'company_external_id', 'warehouse_external_id', 'material_external_id', 'item_id', 'item_code', 'content_signature', 'is_current'))
    digests = {(str(p['companyId']), str(p['warehouseId']), str(r['materialId'])):
        signature({'material': {key: r.get(key) for key in ('code', 'name', 'unit', 'status')}, 'position': p})
        for r in read['rows'] if r.get('matched') for p in r['positions']}
    return {'items': items, 'digests': digests,
            'itemLocks': required_locks(read, items, thresholds, facts, digests)}
