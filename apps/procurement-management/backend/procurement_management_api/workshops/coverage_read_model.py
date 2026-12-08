"""Batch immutable coverage inputs within a GET's production_read_scope only."""
from collections import defaultdict

from django.db.models import Prefetch, prefetch_related_objects

from ..bom.disposition_services import disposition_source
from ..purchases.models import PurchaseAllocation, PurchaseOrder, PurchaseOrderLine, ReturnRequest, ArrivalFollowup
from ..purchases.merge_models import PurchaseMergeSource
from ..warehouse.models import WarehouseFeedback


def coverage_inputs(run):
    from ..production.read_scope import read_once
    return read_once(('coverage-inputs', run.pk, run.row_version), lambda: _load(run))


def _load(run):
    allocations = list(PurchaseAllocation.objects.filter(ledger_id=run.ledger_id, task_id=run.task_product.task_id,
        task_product_id=run.task_product_id, allocation_kind='task', disposition__isnull=False,
        order__kind='purchase', order__status='ordered', order__ordered_contract__isnull=False,
        order__ordered_at__isnull=False).select_related('disposition__bom_run_line__run')
        .defer('disposition__bom_run_line__run__bom_source_snapshot'))
    orders = list(PurchaseOrder.objects.filter(pk__in={a.order_id for a in allocations}).select_related('ordered_contract'))
    prefetch_related_objects(orders,
        Prefetch('lines', queryset=PurchaseOrderLine.objects.order_by('line_no'), to_attr='_read_contract_lines'))
    for pre_purchase in (False, True):
        scoped = [o for o in orders if (o.document_origin == 'pre_purchase') == pre_purchase]
        ordering = ['order_line_id', 'task_product_id', 'allocation_kind'] + (['pre_purchase_id'] if pre_purchase else [])
        prefetch_related_objects(scoped, Prefetch('allocations',
            queryset=PurchaseAllocation.objects.order_by(*ordering), to_attr='_read_coverage_allocations'))
    order_map = {o.pk: o for o in orders}
    lines = {line.pk: line for order in orders for line in order._read_contract_lines}
    prefetch_related_objects(list(lines.values()), 'allocations', Prefetch('warehouse_feedbacks',
        queryset=WarehouseFeedback.objects.filter(is_current=True).defer('source_snapshot'), to_attr='_read_current_feedbacks'))
    merged = set(PurchaseMergeSource.objects.filter(source_id__in=order_map).values_list('source_id', flat=True))
    by_source, returns, followups = defaultdict(list), defaultdict(lambda: 0), {}
    for row in ReturnRequest.objects.filter(order_line_id__in=lines).exclude(status='cancelled').only('order_line_id', 'quantity'):
        returns[row.order_line_id] += row.quantity
    for row in ArrivalFollowup.objects.filter(order_line_id__in=lines).order_by('-created_at', '-id'):
        followups.setdefault(row.order_line_id, row)
    for order in orders:
        order._read_coverage_merged = order.pk in merged
        fields = ['order_line_id', 'task_id', 'task_product_id', 'disposition_id', 'quantity', 'allocation_kind']
        rows = order._read_coverage_allocations
        if order.document_origin == 'pre_purchase':
            fields += ['pre_purchase_id', 'source_required_date', 'source_registered_at']
        order._read_contract_allocations = [{name: getattr(row, name) for name in fields} for row in rows]
    for allocation in allocations:
        allocation.order = order_map[allocation.order_id]
        allocation.order_line = lines[allocation.order_line_id]
        by_source[disposition_source(allocation.disposition.bom_run_line)].append(allocation)
    return dict(by_source=by_source, returns=returns, followups=followups)
