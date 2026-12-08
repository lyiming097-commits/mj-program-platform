"""Translate confirmed procurement demands to stable warehouse reservation owners."""
from uuid import uuid5, NAMESPACE_URL
from ...shared.errors import require
from ...shared.services import signature
from ...inventory.warehouse_plans import find_stock
from .bindings import read_binding, inventory_item
from .models import WarehouseReservationOwner


def owner(task, product, key, split_key, source_signature, existing=None):
    return {'ownerKey': key, 'taskId': str(task.pk), 'taskNumber': task.number,
        'productId': str(product.pk), 'splitKey': split_key, 'sourceSignature': source_signature,
        'version': str(existing.remote_version if existing else 0), 'items': []}


def bom_payload(ctx, run, items, operation_id=None, *, inventory_read=None):
    from ...bom.disposition_services import disposition_source
    target, sources = None, {}
    task, product = run.task_product.task, run.task_product
    key = str(operation_id or uuid5(NAMESPACE_URL, signature({'run': str(run.pk), 'version': run.row_version,
        'items': items, 'user': ctx.user_id})))
    existing = {row.owner_key: row for row in WarehouseReservationOwner.objects.filter(
        task=task, product=product, split_key=run.split_key, owner_key__startswith='bom:')}
    if not existing and not any(row['action'] in ('reserve', 'transfer') for row in items):
        return {'key': key, 'ledgerId': str(run.ledger_id), 'companyId': '', 'scopeSignature': '', 'owners': []}
    lines = {str(row.pk): row for row in run.lines.select_related('item')}
    owners = {}
    for row in items:
        line = lines[str(row['runLineId'])]
        if row.get('_preserveReserve') and row['action'] not in ('reserve', 'transfer'):
            continue
        key = 'bom:' + disposition_source(line)
        record = owners.setdefault(key, owner(task, product, key, run.split_key, run.source_signature, existing.get(key)))
        if row['action'] not in ('reserve', 'transfer'):
            continue
        if target is None:
            target = read_binding(run.ledger_id)
        allocations = row.get('_stockAllocations') or row.get('stockAllocations') or [
            {'snapshotId': row.get('sourceSnapshotId'), 'quantity': row['quantity']}]
        for allocation in allocations:
            stock = find_stock(allocation['snapshotId'])
            item = inventory_item(line.item, allocation['quantity'], target, sources,
                fact=stock, source_ledger_id=row.get('sourceLedgerId'), destination=row)
            positions = [position for material in (inventory_read or {}).get('rows', [])
                if material.get('matched') and str(material['materialId']) == item['materialId'] for position in material['positions']
                if position['warehouseId'] in item['warehouseIds'] and str(position['companyId']) == str(stock.company_external_id)]
            require(len(positions) == len(item['warehouseIds']) and all(position.get('stockVersion') for position in positions),
                '仓储实时库存版本缺失，请刷新后核对', code='WAREHOUSE_STOCK_CHANGED', status=409)
            item['inventoryVersions'] = {position['warehouseId']: position['stockVersion'] for position in positions}
            record['items'].append(item)
    # Changing BOM structure retires obsolete stable plans too; unselected current
    # lines are untouched. Do not let a missing source silently strand a hold.
    current_keys = {'bom:' + disposition_source(line) for line in lines.values()}
    for old in existing.values():
        if old.owner_key.startswith('bom:') and old.owner_key not in current_keys:
            owners.setdefault(old.owner_key, owner(task, product, old.owner_key, run.split_key, run.source_signature, old))
    owners = [record for record in owners.values() if record['items'] or int(record['version']) > 0]
    key = str(operation_id or uuid5(NAMESPACE_URL, signature({'run': str(run.pk), 'version': run.row_version,
        'items': items, 'user': ctx.user_id})))
    if owners and target is None:
        target = read_binding(run.ledger_id)
    return {'key': key, 'ledgerId': str(run.ledger_id), 'companyId': str(target['companyId']) if target else '',
        'scopeSignature': target['scopeSignature'] if target else '', 'owners': owners}


def stock_payload(ctx, task, product, target_item, data, *, binding=None, positions=None):
    target = binding or read_binding(task.ledger_id)
    existing = WarehouseReservationOwner.objects.filter(ledger_id=task.ledger_id, owner_key='stock:' + str(data['operationId'])).first()
    record = owner(task, product, 'stock:' + str(data['operationId']), data.get('splitKey', ''),
        signature({'product': str(product.pk), 'version': task.row_version, 'quantity': data['quantity']}), existing)
    record['items'] = [inventory_item(target_item, data['quantity'], target, {})]
    if data.get('warehouseIds'):
        requested = list(map(str, data['warehouseIds']))
        require(set(requested) <= set(map(str, target['warehouseIds'])), '所选仓库超出绑定范围', status=409)
        record['items'][0]['warehouseIds'] = requested
    if positions is not None:
        selected = record['items'][0]['warehouseIds']
        record['items'][0]['inventoryVersions'] = {row['warehouseId']: row['stockVersion'] for row in positions if row['warehouseId'] in selected}
    return {'key': str(data['operationId']), 'ledgerId': str(task.ledger_id), 'companyId': str(target['companyId']),
        'scopeSignature': target['scopeSignature'], 'owners': [record]}
