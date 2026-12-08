"""Resolve current product classification before approval; approved rows are frozen."""
from django.db.models import Q

from ..product_sync.models import ProductSyncBinding


def intake_product_series(task, products, *, lock=False):
    result = {product.pk: product.series for product in products}
    if task.status != "pending_review":
        return result
    source_ids = {product.source_product_id for product in products if product.source_product_id}
    item_ids = {product.item_id for product in products if not product.source_product_id and product.item_id}
    if not source_ids and not item_ids:
        return result
    bindings = ProductSyncBinding.objects.filter(
        Q(pk__in=source_ids) | Q(item_id__in=item_ids)
    ).select_related("catalog_product__series").order_by("source_product_id")
    if lock:
        bindings = bindings.select_for_update(of=("self",))
    bindings = list(bindings)
    by_source = {binding.pk: binding for binding in bindings}
    by_item = {binding.item_id: binding for binding in bindings if binding.item_id}
    for product in products:
        if product.execution_mode == "direct_purchase":
            continue
        binding = by_source.get(product.source_product_id) if product.source_product_id else by_item.get(product.item_id)
        if binding and binding.catalog_product_id:
            result[product.pk] = binding.catalog_product.series
    return result
