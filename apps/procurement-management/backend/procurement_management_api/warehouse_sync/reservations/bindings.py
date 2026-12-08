"""Use administrator-established scope and stable material bindings, not names."""
from ...shared.errors import require
from ..client import WarehouseClient


def read_binding(ledger_id, *, client=None):
    client, cursor, rows, scope, seen = client or WarehouseClient(), None, [], None, set()
    while True:
        page = client.page('bindings', ledger_id, cursor)
        require(scope is None or scope == page['scopeSignature'], '采购仓储绑定已变化，请刷新', code='BINDING_CHANGED', status=409)
        scope = page['scopeSignature']
        rows.extend(value['payload'] for value in page['items'])
        cursor = page.get('nextCursor')
        if not cursor:
            break
        require(cursor not in seen, '绑定分页游标重复', code='WAREHOUSE_INVALID_RESPONSE', status=502)
        seen.add(cursor)
    connections = [row for row in rows if row.get('type') == 'connection']
    require(len(connections) == 1 and str(connections[0]['ledgerId']) == str(ledger_id),
        '请管理员先配置采购账套、仓储公司及允许仓库绑定', code='BINDING_REQUIRED', status=409)
    return {**connections[0], 'scopeSignature': scope,
        'materials': {str(row['itemId']): row for row in rows if row.get('type') == 'material' and row.get('itemId')}}


def inventory_item(item, quantity, target, cache, *, fact=None, source_ledger_id=None, destination=None):
    source = target
    if fact and str(fact.company_external_id) != str(target['companyId']):
        require(source_ledger_id, '跨公司库存必须明确选择调出账套，不能自动推断', code='TRANSFER_SOURCE_REQUIRED', status=409)
        cache.setdefault(str(source_ledger_id), None)
        if cache[str(source_ledger_id)] is None:
            cache[str(source_ledger_id)] = read_binding(source_ledger_id)
        source = cache[str(source_ledger_id)]
    binding = source['materials'].get(str(item.pk))
    require(binding and binding['unit'] == item.unit, '物料缺少稳定仓储绑定或基本单位不一致，请管理员核对', code='WAREHOUSE_MATERIAL_UNBOUND', status=409)
    warehouses = [str(fact.warehouse_external_id)] if fact else list(map(str, source['warehouseIds']))
    require(set(warehouses) <= set(map(str, source['warehouseIds'])) and bool(warehouses), '所选库存超出允许仓库范围', code='WAREHOUSE_SCOPE_INVALID', status=409)
    require(not fact or str(fact.material_external_id) == str(binding['materialId']) and str(fact.company_external_id) == str(source['companyId']),
        '库存与已确认物料或公司绑定不一致', code='WAREHOUSE_MATERIAL_UNBOUND', status=409)
    result = {'materialId': str(binding['materialId']), 'itemId': str(item.pk), 'unit': item.unit,
        'quantity': str(quantity), 'warehouseIds': warehouses,
        'sourceLedgerId': str(source['ledgerId']), 'sourceScopeSignature': source['scopeSignature']}
    if str(source['companyId']) != str(target['companyId']):
        require(destination and destination.get('toWarehouseId') and destination.get('toLocationId'),
            '跨公司库存须明确选择调入仓库和库位', code='INVALID_TRANSFER_DESTINATION', status=409)
        result.update({key: destination[key] for key in ('toWarehouseId', 'toLocationId')})
    return result
