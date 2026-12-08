"""Replace unposted BOM issue documents while preserving every physical hold."""
from django.db import transaction
from ...operations.models import OutboundOrder, OutboundOrderEvent
from ...application.common import record_event
from ...companies.scope import get_company
from ..models import InventoryLedgerEntry
from .models import StockReservationAllocation
from .allocation import event


def eligibility(doc, allocations):
    if doc.stock_posted or any(x.consumed_quantity for x in allocations) or InventoryLedgerEntry.objects.filter(outbound_order_line__outbound_order=doc).exists():
        return False, '保留已出库或已记账历史'
    if (doc.outbound_type != '其他出库' or not allocations or doc.lines.count() != len(allocations)
            or any(not x.reservation.owner_key.startswith('bom:') for x in allocations)):
        return False, '存在非 BOM 备料明细，不转换'
    if any(x.reservation.frozen_by_id or x.reservation.cancel_requested
            or x.reservation.status != 'active' or x.reservation.command.status != 'confirmed' for x in allocations):
        return False, '预留处理中或已取消，稍后重新核对'
    return True, '待转换为生产领料，库存预留保持不变'


def preview(company_id=None):
    query = OutboundOrder.objects.filter(outbound_type='其他出库',
        lines__stock_reservation_allocation__reservation__owner_key__startswith='bom:').distinct()
    if company_id is not None:
        query = query.filter(company_id=company_id)
    rows = []
    for doc in query.order_by('company_id', 'pk'):
        allocations = list(StockReservationAllocation.objects.filter(outbound_line__outbound_order=doc).select_related('reservation__command'))
        valid, reason = eligibility(doc, allocations)
        rows.append({'id':doc.pk, 'number':doc.document_no, 'companyId':str(doc.company_id), 'eligible':valid, 'reason':reason})
    return rows


@transaction.atomic
def convert(doc_id, actor):
    initial = OutboundOrder.objects.get(pk=doc_id)
    get_company(initial.company_id, required=True, active=True, lock=True)
    doc = OutboundOrder.objects.select_for_update().get(pk=doc_id)
    allocations = list(StockReservationAllocation.objects.select_for_update().filter(
        outbound_line__outbound_order=doc).select_related('reservation__command'))
    if not allocations:
        return 'already-converted'
    valid, _ = eligibility(doc, allocations)
    if not valid:
        return 'posted-or-ineligible'
    before = doc.status
    for allocation in allocations:
        allocation.legacy_outbound_line_id = allocation.outbound_line_id
        allocation.outbound_line = None
        allocation.save(update_fields=['outbound_line', 'legacy_outbound_line'])
        row = allocation.reservation
        row.purpose = 'production'
        row.save(update_fields=['purpose', 'updated_at'])
        event(row, actor, 'convert-production', allocation, text='原备料单 ' + doc.document_no + ' 转为待关联生产任务，库存预留保持不变')
    doc.status = '已取消'
    doc.save(update_fields=['status', 'updated_at'])
    record_event(OutboundOrderEvent, 'outbound_order', doc, actor,
        'BOM 备料转接生产领料，原单保留追溯；库存预留未释放，库存未扣减', before=before, after=doc.status)
    return 'converted'
