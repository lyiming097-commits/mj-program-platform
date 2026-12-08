"""Read the warehouse authority; local legacy safety values are never a fallback."""
from ..warehouse_sync.models import WarehouseObjectBinding
from .models import WarehouseMaterialThreshold


def warehouse_threshold(item):
    threshold = WarehouseMaterialThreshold.objects.filter(item=item, item_code=item.code, unit=item.unit, is_current=True).first()
    if not threshold or not item.enabled:
        return None
    if WarehouseObjectBinding.objects.filter(kind='material', external_id=threshold.material_external_id).exclude(target_id=item.pk).exists():
        return None
    return threshold


def refresh_threshold(item, ledger_id):
    from ..warehouse_sync.live_inventory import read_inventory, apply_inventory_read
    read = read_inventory(ledger_id, [item.pk])
    apply_inventory_read(read)
    return warehouse_threshold(item)
