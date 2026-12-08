"""Accept only exact local identities backed by a current verified binding."""
from .models import WarehouseMaterialIdentity


def outbound_allocations(owner, line, allocations):
    company = str(owner.facts.get('companyId') or '')
    if not company or not line.item_id:
        return []
    rows = [row for row in allocations if isinstance(row, dict) and row.get('kind') == 'outbound'
        and str(row.get('companyId', '')) == company
        and str(row.get('unit') or line.unit) == line.unit]
    identities = set(WarehouseMaterialIdentity.objects.filter(
        item_id=line.item_id, item_code=line.item_code, unit=line.unit,
        company_external_id=company, is_current=True).values_list(
            'warehouse_external_id', 'material_external_id'))
    result = []
    for row in rows:
        if row.get('itemId') and str(row['itemId']) != str(line.item_id):
            continue
        if row.get('materialId'):
            if (str(row.get('warehouseId', '')), str(row['materialId'])) not in identities:
                continue
        elif str(row.get('itemId', '')) != str(line.item_id):
            continue
        result.append(row)
    return result
