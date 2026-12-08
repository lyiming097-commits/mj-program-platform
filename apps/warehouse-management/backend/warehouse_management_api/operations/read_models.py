"""Batch the facts used by workflow lists without changing command objects or versions."""
from django.db.models import Min, prefetch_related_objects


RELATED = {
    'inboundorder': ('company', 'lines__location__warehouse', 'lines__lot', 'events', 'putaway_assignments', 'consumption_orders',
        'purchase_returns', 'lines__purchase_return_lines__purchase_return'),
    'outboundorder': ('company', 'lines__balance', 'lines__location__warehouse', 'lines__lot', 'lines__return_lines', 'events', 'sales_request', 'sales_approval', 'sales_delivery_push'),
    'productionrequisition': ('company', 'lines', 'events', 'production_task'),
    'inventorycount': ('company','lines__material','lines__lot','lines__location','events'),
    'transferorder': ('company', 'from_warehouse__company', 'to_warehouse__company',
        'lines__from_location', 'lines__to_location', 'lines__lot', 'lines__material', 'lines__source_balance', 'lines__to_material', 'lines__to_lot', 'events'),
    'purchasereturn': ('company', 'events', 'purchase_order', 'original_inbound', 'outbound_order',
        'lines__original_inbound_line__inbound_order__warehouse', 'lines__original_inbound_line__location',
        'lines__balance__warehouse', 'lines__balance__location', 'lines__balance__lot'),
}


def prefetch_workflow_rows(data):
    rows=list(data.all() if hasattr(data, 'all') else data)
    from ..integrations.procurement.representations import prefetch_collaboration
    prefetch_collaboration(rows)
    kind=rows[0]._meta.model_name if rows else None
    if kind in RELATED:
        prefetch_related_objects(rows, *RELATED[kind])
        if kind in ('outboundorder', 'transferorder'):
            from ..inventory.reservations.models import StockReservationAllocation
            relation = 'outbound_line' if kind == 'outboundorder' else 'transfer_line'
            document = 'outbound_order' if kind == 'outboundorder' else 'transfer_order'
            entries = list(StockReservationAllocation.objects.filter(**{relation+'__'+document+'__in': rows}).select_related('reservation__command'))
            by_line = {getattr(entry, relation+'_id'): entry for entry in entries}
            for doc in rows:
                doc._reservation_allocations = []
                for line in doc.lines.all():
                    line._reservation_allocation = by_line.get(line.pk)
                    if line._reservation_allocation:
                        doc._reservation_allocations.append(line._reservation_allocation)
        if kind == 'inboundorder':
            from ..inventory.models import InventoryLedgerEntry
            times={row['inbound_order_line__inbound_order_id']: row['posted_at'] for row in
                InventoryLedgerEntry.objects.filter(inbound_order_line__inbound_order_id__in=[doc.pk for doc in rows])
                .values('inbound_order_line__inbound_order_id').annotate(posted_at=Min('occurred_at'))}
            for doc in rows:
                doc._warehouse_posted_at=times.get(doc.pk)
    return rows


def line_rows(doc):
    if 'lines' in getattr(doc, '_prefetched_objects_cache', {}):
        return sorted(doc.lines.all(), key=lambda row: (row.line_no, row.pk))
    return doc.lines.order_by('line_no', 'pk')


def event_rows(doc):
    if 'events' in getattr(doc, '_prefetched_objects_cache', {}):
        return sorted(doc.events.all(), key=lambda row: (row.occurred_at, row.pk), reverse=True)
    return doc.events.order_by('-occurred_at', '-pk')
