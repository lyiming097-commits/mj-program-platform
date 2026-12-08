"""Warehouse snapshots are cumulative observations, not individual stock postings."""
from decimal import Decimal

from django.db.models import Q

from ...warehouse.models import WarehouseFeedback


def quantity(value):
    formatted = format(Decimal(str(value)), "f")
    return formatted.rstrip("0").rstrip(".") if "." in formatted else formatted


def warehouse_events(task, events, *, ctx=None):
    auxiliary_lines = set(task.purchase_allocations.filter(
        task_product__execution_mode='direct_purchase').values_list('order_line_id', flat=True))
    scope = (Q(task=task) | Q(task_product__task=task)
             | Q(order_line__allocations__task=task)
             | Q(production_line__order__task=task))
    rows = WarehouseFeedback.objects.filter(scope, ledger_id=task.ledger_id).select_related(
        "order_line__order", "production_line__order", "task_product").distinct().order_by("as_of", "source_revision", "id")
    if ctx is not None:
        from ...access.reserve_scope import product_ids
        allowed = product_ids(ctx, task)
        if allowed is not None:
            from ...access.permissions import task_purchases
            from ...production.queries import visible_production
            rows = rows.filter(Q(task_product_id__in=allowed) |
                Q(order_line__order__in=task_purchases(ctx, task)) |
                Q(production_line__order__in=visible_production(ctx)))
    previous = {}
    for row in rows:
        key = (row.kind, row.order_line_id, row.production_line_id, row.task_product_id, row.task_id)
        before = previous.get(key, {})
        snapshot = row.source_snapshot or {}
        number = snapshot.get("documentNumber", "")
        if not number:
            number = row.order_line.order.number if row.order_line_id else row.production_line.order.number if row.production_line_id else task.number
        item = row.order_line.item_name if row.order_line_id else row.production_line.item_name if row.production_line_id else row.task_product.item_name if row.task_product_id else ""
        states = {}
        if row.kind == "finished_issue":
            states["shipping"] = (row.qualified_quantity,)
        else:
            if row.inspection_required and (row.kind != "purchase_receipt" or row.order_line_id in auxiliary_lines):
                states["quality"] = (row.inspected_quantity, row.abnormal_quantity)
            states["warehouse"] = (row.qualified_quantity,)
        for node, state in states.items():
            if state == before.get(node, (Decimal(0),) * len(state)):
                continue
            text = {"quality": "仓储质检回执更新", "warehouse": "仓储入库回执更新", "shipping": "仓储出库回执更新"}[node]
            result = (f"累计已检 {quantity(state[0])}，不合格 {quantity(state[1])}" if node == "quality"
                      else f"累计{'已出库' if node == 'shipping' else '合格入库净量'} {quantity(state[0])}")
            events.add(f"warehouse:{row.pk}:{node}", node, text, row.as_of, number=number,
                       result=f"{item} · {result}" if item else result, source="仓储",
                       time_label="事实时间", action=f"warehouse_{node}")
        previous[key] = states
