"""Read-only projections of quality, posted goods and supplier-return evidence."""
from decimal import Decimal
from django.db.models import Min
from ..inventory.models import InventoryLedgerEntry
from .purchase_returns import PurchaseReturnLine


def posted_at(doc):
    if hasattr(doc, '_warehouse_posted_at'):
        return doc._warehouse_posted_at.isoformat() if doc._warehouse_posted_at else None
    value = InventoryLedgerEntry.objects.filter(inbound_order_line__inbound_order=doc).aggregate(value=Min('occurred_at'))['value']
    return value.isoformat() if value else None


def purchase_handling(doc):
    if not doc.purchase_order_id:
        return None
    if doc.workflow_version < 2:
        return {'legacy': True, 'warehouseHandled': bool(doc.stock_posted), 'lines': []}
    if 'lines' in getattr(doc, '_prefetched_objects_cache', {}):
        returns=[row for line in doc.lines.all() for row in line.purchase_return_lines.all()
            if row.purchase_return.return_type == '未入库不合格']
    else:
        returns = list(PurchaseReturnLine.objects.filter(original_inbound_line__inbound_order=doc,
            purchase_return__return_type='未入库不合格').select_related('purchase_return'))
    rows = []
    for line in doc.lines.all():
        linked = [row for row in returns if row.original_inbound_line_id == line.pk]
        handed = sum((row.quantity for row in linked if row.purchase_return.status in ('已下推', '已退回')), Decimal('0'))
        returned = sum((row.quantity for row in linked if row.purchase_return.status == '已退回'), Decimal('0'))
        accepted, rejected = line.accepted_quantity or Decimal('0'), line.rejected_quantity or Decimal('0')
        rows.append({'lineId': str(line.pk), 'unit': line.unit, 'acceptedPosted': str(accepted if doc.stock_posted else 0),
            'rejectedHandedOff': str(handed), 'rejectedReturned': str(returned),
            'goodsDone': accepted == 0 or doc.stock_posted, 'rejectsDone': handed >= rejected,
            'returnIds': [str(row.purchase_return_id) for row in linked]})
    return {'legacy': False, 'qualityReviewed': doc.quality_checked,
        'warehouseHandled': doc.status != '作废' and doc.quality_checked and all(row['goodsDone'] and row['rejectsDone'] for row in rows),
        'lines': rows}
