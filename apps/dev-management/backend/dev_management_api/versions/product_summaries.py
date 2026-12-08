from django.db.models import Count, Q

from ..catalogs.archive_ownership import archive_ownership
from ..catalogs.models import CustomProductNode
from ..shared.exceptions import DomainError
from .models import VersionBranch
from .product_payloads import prepare_product_nodes, product_active, product_path, product_summary


def summary_filters(params):
    result = {key: params[key] for key in ("productSource", "customTreeId", "includeInactive", "materialArea") if key in params}
    if result.get("productSource") and result["productSource"] not in dict(VersionBranch.PRODUCT_SOURCE_CHOICES):
        raise DomainError("产品来源无效", code="INVALID_VERSION_PRODUCT_QUERY")
    if "customTreeId" in result:
        try:
            value = int(result["customTreeId"])
            if value < 1:
                raise ValueError
        except (TypeError, ValueError) as exc:
            raise DomainError("自定义产品树无效", code="INVALID_VERSION_PRODUCT_QUERY") from exc
        result["customTreeId"] = value
    return result


def product_summaries(queryset, request_context=None):
    identity = ("product_source", "product_archive_id", "custom_product_id")
    counts = list(queryset.order_by().values(*identity).annotate(
        main_count=Count("pk", filter=Q(branch_type=VersionBranch.TYPE_MAIN), distinct=True),
        log_count=Count("logs", filter=Q(logs__deleted_at__isnull=True), distinct=True),
    ).order_by(*identity))
    snapshots = {}
    # The first row uses exactly the existing branch order, preserving history labels.
    for row in queryset.values(
        *identity, "product_domain_name", "product_category_a_name", "product_category_b_name",
        "product_name_snapshot", "product_kingdee_code_snapshot",
    ):
        snapshots.setdefault(tuple(row[key] for key in identity), row)
    custom_ids = {row["custom_product_id"] for row in counts if row["custom_product_id"]}
    nodes = {node.pk: node for node in CustomProductNode.all_objects.filter(pk__in=custom_ids).select_related("tree")}
    context = {}
    prepare_product_nodes(nodes.values(), context)
    ownership = archive_ownership(request_context or {}) if any(row["product_source"] == "archive" for row in counts) else None
    result = []
    for row in counts:
        snapshot = snapshots[tuple(row[key] for key in identity)]
        node = nodes.get(row["custom_product_id"])
        archive = ownership.payload({
            **snapshot,
            "product_source": row["product_source"],
            "product_scope_level": "product",
            "product_archive_id": row["product_archive_id"],
        }) if ownership is not None and row["product_source"] == "archive" else None
        result.append({
            "productSource": row["product_source"], "productArchiveId": row["product_archive_id"],
            "customProductId": row["custom_product_id"], "customTreeId": node.tree_id if node else None,
            "customTreeName": node.tree.name if node else "",
            "customProduct": product_summary(node, context) if node else None,
            "productPath": product_path(node, context) if node else (archive["productPath"] if archive else [
                {"kind": kind, "name": snapshot[field]}
                for kind, field in (
                    ("productDomain", "product_domain_name"), ("categoryA", "product_category_a_name"),
                    ("categoryB", "product_category_b_name"), ("product", "product_name_snapshot"),
                ) if snapshot[field]
            ]),
            "productIsActive": archive["productIsActive"] if archive else (product_active(node, context) if node else None),
            "productIsDeleted": archive["productIsDeleted"] if archive else (
                bool(node.deleted_at or node.tree.deleted_at) if node else None
            ),
            "productDomain": archive["productDomain"] if archive else snapshot["product_domain_name"],
            "productCategoryA": archive["productCategoryA"] if archive else snapshot["product_category_a_name"],
            "productCategoryB": archive["productCategoryB"] if archive else snapshot["product_category_b_name"],
            "product": archive["product"] if archive else snapshot["product_name_snapshot"],
            "productKingdeeCode": archive["productKingdeeCode"] if archive else snapshot["product_kingdee_code_snapshot"],
            "mainBranchCount": row["main_count"], "versionCount": row["log_count"],
        })
    return result
