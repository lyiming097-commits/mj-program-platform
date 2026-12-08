"""Project product collections and the legacy single-product projection."""
from ..catalogs.archive_ownership import archive_ownership
from ..catalogs.product_reads import prepare_product_nodes, product_active, product_path, product_summary

SNAPSHOT_FIELDS = (
    "product_source", "product_archive_id", "custom_product", "product_domain_name",
    "product_category_a_name", "product_category_b_name", "product_name_snapshot",
    "product_kingdee_code_snapshot",
)


def product_key(record):
    if isinstance(record, dict):
        source = record.get("product_source")
        product_id = record.get("product_archive_id") if source == "archive" else (
            record.get("custom_product_id") or getattr(record.get("custom_product"), "pk", None)
        )
    else:
        source = record.product_source
        product_id = record.product_archive_id if source == "archive" else record.custom_product_id
    return source, product_id


def project_product_records(project):
    records = list(project.product_links.all() if "product_links" in getattr(project, "_prefetched_objects_cache", {})
                   else project.product_links.select_related("custom_product__tree"))
    # Compatibility for legacy ORM callers; all API writes materialize the collection.
    if not records and (project.product_archive_id or project.custom_product_id):
        return [project]
    return records


def product_record_snapshot(record):
    return {field: getattr(record, field) for field in SNAPSHOT_FIELDS}


def project_products_payload(project, context=None):
    context = context if context is not None else {}
    records = project_product_records(project)
    prepare_product_nodes((record.custom_product for record in records if record.custom_product_id), context)
    ownership = archive_ownership(context) if any(record.product_source == "archive" for record in records) else None
    result = []
    for record in records:
        node = record.custom_product if record.custom_product_id else None
        archive = ownership.payload(record) if ownership is not None and record.product_source == "archive" else None
        path = product_path(node, context) if node else (archive["productPath"] if archive else [
            {"kind": kind, "name": name} for kind, name in (
                ("productDomain", record.product_domain_name), ("categoryA", record.product_category_a_name),
                ("categoryB", record.product_category_b_name), ("product", record.product_name_snapshot),
            ) if name
        ])
        domain = archive["productDomain"] if archive else record.product_domain_name
        category_a = archive["productCategoryA"] if archive else record.product_category_a_name
        category_b = archive["productCategoryB"] if archive else record.product_category_b_name
        name = archive["product"] if archive else record.product_name_snapshot
        kingdee_code = archive["productKingdeeCode"] if archive else record.product_kingdee_code_snapshot
        is_active = archive["productIsActive"] if archive else (product_active(node, context) if node else None)
        is_deleted = archive["productIsDeleted"] if archive else (
            bool(node.deleted_at or node.tree.deleted_at) if node is not None else None
        )
        result.append({
            "productSource": record.product_source, "productArchiveId": record.product_archive_id,
            "customProductId": record.custom_product_id, "customTreeId": node.tree_id if node else None,
            "customProduct": product_summary(node, context) if node else None,
            "productPath": path or getattr(record, "product_path_snapshot", []),
            "productIsActive": is_active, "productIsDeleted": is_deleted,
            "productDomain": domain, "productCategoryA": category_a,
            "productCategoryB": category_b, "product": name,
            "productKingdeeCode": kingdee_code,
        })
    return result
