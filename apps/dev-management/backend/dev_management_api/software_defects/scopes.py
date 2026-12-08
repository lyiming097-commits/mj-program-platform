from __future__ import annotations

from ..catalogs.models import CustomProductNode
from ..requirements.scopes import product_identity


def software_defect_matches_product(defect, source, *, require_active=False, context=None, allow_unassigned=False) -> bool:
    from ..catalogs.product_reads import prepare_product_nodes, product_active
    if hasattr(source, "product_links"):
        from ..projects.products import project_product_records, product_record_snapshot
        records = project_product_records(source)
        # Opt in only for formal conversion; ordinary product-scoped links stay strict.
        if allow_unassigned and not records:
            return True
        context = context if context is not None else {}
        prepare_product_nodes((row.custom_product for row in records if row.custom_product_id), context)
        return any(software_defect_matches_product(
            defect, product_record_snapshot(row), require_active=require_active, context=context,
        ) for row in records)
    product = product_identity(source)
    defect_source = getattr(defect, "product_source", None) or "custom"
    if product["product_source"] != defect_source:
        return False
    if defect_source == "archive":
        from ..requirements.scopes import requirement_matches_product

        if require_active:
            product_id = product.get("product_archive_id")
            if product_id:
                from ..catalogs.product_archive_client import ProductCatalogError, product_catalog_activity_map
                try:
                    if product_catalog_activity_map().get(int(product_id)) is not True:
                        return False
                except ProductCatalogError:
                    return False
        return requirement_matches_product(defect, source, context=context)
    if not product["custom_product_id"]:
        return False
    product_node = source.get("custom_product") if isinstance(source, dict) else getattr(source, "custom_product", None)
    product_node = product_node or CustomProductNode.all_objects.select_related("tree").filter(
        pk=product["custom_product_id"],
        kind=CustomProductNode.KIND_PRODUCT,
    ).first()
    if product_node is None or not defect.custom_scope_node_id:
        return False
    if require_active and not product_active(product_node, context if context is not None else {}):
        return False
    return (
        product_node.tree_id == defect.custom_scope_node.tree_id
        and defect.custom_scope_node_id in product_node.path_ids
    )
