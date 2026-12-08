"""Cache warehouse-owned thresholds once per material, never per company or ledger."""
from decimal import Decimal
from django.utils import timezone
from django.db import connection
from ..inventory.models import WarehouseMaterialThreshold
from ..shared.errors import require


def apply_material_thresholds(read, items, observed, *, locked=None):
    if connection.vendor == 'postgresql':
        from .threshold_writer import apply_thresholds_postgres
        return apply_thresholds_postgres(read, items, observed, locked=locked)
    matched = [row for row in read['rows'] if row.get('matched')]
    cached = {row.material_external_id: row for row in
              WarehouseMaterialThreshold.objects.select_for_update(no_key=True)
              .filter(material_external_id__in=[row['materialId'] for row in matched]).order_by('pk')}
    missing = []
    for row in matched:
        if row['materialId'] not in cached:
            item = items.get((row['code'], row['unit']))
            missing.append(WarehouseMaterialThreshold(material_external_id=row['materialId'],
                item_id=item.pk if item else None, item_code=row['code'], unit=row['unit'],
                safety_quantity=Decimal(row['safetyQuantity']), is_current=True, as_of=observed,
                created_by_user_id='service:procurement-warehouse-summary'))
    if missing:
        WarehouseMaterialThreshold.objects.bulk_create(sorted(missing,key=lambda row:row.material_external_id),
                                                       batch_size=1000,ignore_conflicts=True)
        # Re-read under locks: a concurrent first observation may have won the
        # unique key. Its version/time must still pass the existing protection.
        cached = {row.material_external_id: row for row in
                  WarehouseMaterialThreshold.objects.select_for_update(no_key=True)
                  .filter(material_external_id__in=[row['materialId'] for row in matched]).order_by('pk')}
    seen, changed_rows, unchanged = set(), [], []
    updated_at = timezone.now()
    for row in read['rows']:
        if not row.get('matched'):
            continue
        item = items.get((row['code'], row['unit']))
        values = {'item_id': item.pk if item else None, 'item_code': row['code'], 'unit': row['unit'],
                  'safety_quantity': Decimal(row['safetyQuantity']), 'is_current': True, 'as_of': observed}
        threshold, created = cached[row['materialId']], False
        require(threshold.as_of <= observed, '仓储物料参数已有更新读取，请刷新', code='WAREHOUSE_STOCK_CHANGED', status=409)
        if not created:
            changed = any(getattr(threshold, key) != value for key, value in values.items() if key != 'as_of')
            for key, value in values.items():
                setattr(threshold, key, value)
            threshold.row_version += int(changed)
            threshold.updated_at = updated_at
            if changed:
                changed_rows.append(threshold)
            else:
                unchanged.append(threshold.pk)
        seen.add(threshold.pk)
    if changed_rows:
        WarehouseMaterialThreshold.objects.bulk_update(changed_rows,
            ['item', 'item_code', 'unit', 'safety_quantity', 'is_current', 'as_of', 'row_version', 'updated_at'], batch_size=1000)
    if unchanged:
        WarehouseMaterialThreshold.objects.filter(pk__in=unchanged).update(as_of=observed, updated_at=updated_at)
    scope = WarehouseMaterialThreshold.objects.all()
    if not read['full']:
        scope = scope.filter(item_code__in=[row['code'] for row in read['rows']])
    stale = scope.exclude(pk__in=seen)
    require(not stale.filter(as_of__gt=observed).exists(), '仓储物料参数已有更新读取，请刷新', code='WAREHOUSE_STOCK_CHANGED', status=409)
    stale.filter(is_current=True).update(is_current=False)
