"""Shared supply coverage rules for making and editing purchase documents."""
from ..catalogs.models import Item
from ..shared.errors import DomainError
from .supply_models import SupplierSupply


def require_supplied_items(profile, items, *, kind='purchase', lock=False):
    """Check frozen item IDs and units, locking items before their relations."""
    item_ids = {row['itemId'] for row in items if row.get('itemId')}
    catalog = Item.objects.filter(pk__in=item_ids).order_by('pk')
    relations = SupplierSupply.objects.filter(
        supplier_id=profile.supplier_id, item_id__in=item_ids, kind=kind, enabled=True,
    ).order_by('pk')
    if lock:
        catalog = catalog.select_for_update()
        relations = relations.select_for_update()
    current = {row.pk: row for row in catalog}
    supplied = {
        (row.item_id, current[row.item_id].unit)
        for row in relations
        if row.item_id in current and current[row.item_id].enabled
        and (not row.source_unit or row.source_unit == current[row.item_id].unit)
    }
    missing = [{**{key: value for key, value in row.items() if key != 'itemId'},
                'supplierName': profile.supplier.name}
               for row in items if (row.get('itemId'), row.get('unit', '')) not in supplied]
    if missing:
        names = '、'.join(f"{row.get('itemCode', '')} {row.get('itemName', '')}".strip() for row in missing)
        raise DomainError(f"供应商{profile.supplier.name}未建立所选物料的启用供货关系：{names}",
                          code='SUPPLIER_ITEM_UNAVAILABLE', status=409,
                          detail={'supplierProfileId': str(profile.pk),
                                  'supplierName': profile.supplier.name, 'items': missing})
