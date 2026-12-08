from collections import defaultdict
from uuid import UUID, uuid5
from ....shared.errors import require


def payload_for(report, key):
    groups = defaultdict(list)
    positions = {(row['materialId'], part['companyId'], part['warehouseId']): part
        for row in (report['inventory'] or {}).get('rows', []) if row.get('matched') for part in row['positions']}
    for plan in report['plans']:
        target = report['bindings'][plan['ledgerId']]
        material = target['materials'][plan['itemId']]
        items = []
        for part in plan['allocations'] or [{'sourceLedgerId': plan['ledgerId'], 'quantity': plan['quantity']}]:
            source = report['bindings'][part['sourceLedgerId']]
            warehouses = [part['warehouseId']] if part.get('warehouseId') else list(map(str, source['warehouseIds']))
            versions = {warehouse: positions[(str(material['materialId']), str(source['companyId']), warehouse)]['stockVersion']
                for warehouse in warehouses if (str(material['materialId']), str(source['companyId']), warehouse) in positions}
            require(versions and len(versions) == len(warehouses), '库存位置或版本缺失，禁止历史切换', code='WAREHOUSE_STOCK_CHANGED', status=409)
            items.append({'materialId': str(material['materialId']), 'itemId': plan['itemId'], 'unit': plan['unit'],
                'quantity': part['quantity'], 'warehouseIds': warehouses, 'inventoryVersions': versions,
                'sourceLedgerId': part['sourceLedgerId'], 'sourceScopeSignature': source['scopeSignature']})
        groups[plan['ledgerId']].append({key: plan[key] for key in ('ownerKey','taskId','taskNumber','productId','splitKey','sourceSignature','version')} | {'items': items})
    values = []
    for ledger_id, owners in sorted(groups.items()):
        binding = report['bindings'][ledger_id]
        require(len(owners) <= 200, '单账套历史依据超过200项，请先核对切换范围；不能部分抢占', code='HISTORY_BATCH_LIMIT', status=409)
        values.append({'key': str(uuid5(UUID(str(key)), ledger_id)), 'ledgerId': ledger_id,
            'companyId': str(binding['companyId']), 'scopeSignature': binding['scopeSignature'], 'owners': owners})
    base = report['bindings'][report['ledgerIds'][0]]
    return {'key': str(key), 'ledgerId': str(base['ledgerId']), 'companyId': str(base['companyId']),
        'scopeSignature': base['scopeSignature'], 'groups': values}
