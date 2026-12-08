"""Warehouse/material version vectors, independent of the allocation order."""
from collections import defaultdict
from ...application.contracts import signature


def stock_version(rows):
    return signature(sorted((int(pk), int(version)) for pk, version in rows))


def inventory_versions(balances):
    rows = defaultdict(list)
    for stock in balances.values():
        rows[(str(stock.material_id), str(stock.warehouse_id))].append((stock.pk, stock.row_version))
    return {key: stock_version(values) for key, values in rows.items()}


def validate_versions(specs, balances, *, snapshot=None):
    from .allocation import require
    versions = inventory_versions(balances) if snapshot is None else snapshot
    for values in specs.values():
        for item, _, warehouses, _ in values:
            expected = item.get('inventoryVersions')
            if expected is None:
                continue  # Compatibility for clients before the explicit reservation cutover.
            require(isinstance(expected, dict) and set(expected) == set(warehouses),
                '请刷新所选仓库的实时库存并重新核对', 'WAREHOUSE_STOCK_CHANGED')
            for warehouse in warehouses:
                current = versions.get((str(item['materialId']), warehouse), stock_version([]))
                require(expected[warehouse] == current, '库存版本已变化，请刷新后核对，原草稿保留', 'WAREHOUSE_STOCK_CHANGED')
