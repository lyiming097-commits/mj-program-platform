"""Batch saved BOM projections, preserving history across each product's runs."""
from collections import defaultdict

from django.db.models import F, Prefetch, prefetch_related_objects

from ..production.models import ProductionOrder
from ..purchases.models import PurchaseOrder, PurchaseAllocation
from ..purchases.prepurchase_models import PrePurchase
from .models import BomRunLine, MaterialDisposition


def prepare_run_page(rows, ctx):
    if not rows:
        return
    prefetch_related_objects(rows, Prefetch("lines", queryset=BomRunLine.objects.order_by("line_no")))
    product_ids = {row.task_product_id for row in rows}
    dispositions = MaterialDisposition.objects.filter(
        bom_run_line__run__task_product_id__in=product_ids).annotate(
        _read_product_id=F("bom_run_line__run__task_product_id"))
    by_product, purchases, production = defaultdict(list), defaultdict(list), defaultdict(list)
    pre_purchases = defaultdict(list)
    for source in PrePurchase.objects.filter(task_product_id__in=product_ids):
        pre_purchases[source.task_product_id, source.split_key].append(source)
    for disposition in dispositions:
        by_product[disposition._read_product_id].append(disposition)
    purchase_query = PurchaseOrder.objects.filter(lines__disposition__in=dispositions).exclude(
        status="cancelled").annotate(_read_product_id=F("lines__disposition__bom_run_line__run__task_product_id")).distinct()
    for order in purchase_query:
        purchases[order._read_product_id].append(order)
    seen = {(product_id, order.pk) for product_id, orders in purchases.items() for order in orders}
    for allocation in PurchaseAllocation.objects.filter(pre_purchase__isnull=False,
            task_product_id__in=product_ids).exclude(order__status="cancelled").select_related('order'):
        key = (allocation.task_product_id, allocation.order_id)
        if key not in seen:
            purchases[key[0]].append(allocation.order)
            seen.add(key)
    production_query = ProductionOrder.objects.filter(disposition__in=dispositions).exclude(
        status="cancelled").annotate(_read_product_id=F("disposition__bom_run_line__run__task_product_id"))
    for order in production_query:
        production[order._read_product_id].append(order)
    for row in rows:
        row._read_dispositions = by_product[row.task_product_id]
        row._read_purchase_drafts = purchases[row.task_product_id]
        row._read_production_drafts = production[row.task_product_id]
        row._read_pre_purchases = pre_purchases[row.task_product_id, row.split_key]
