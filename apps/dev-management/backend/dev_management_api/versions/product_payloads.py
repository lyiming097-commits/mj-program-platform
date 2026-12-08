"""Batch product paths and activity for version reads without changing snapshots."""

from ..catalogs.models import CustomProductNode
from ..catalogs.custom_product_service import custom_node_path_payload, custom_product_summary_payload
from ..catalogs.archive_ownership import archive_ownership


def prepare_product_nodes(nodes, context):
    cache = context.setdefault("_version_product_nodes", {})
    missing_ids = context.setdefault("_version_product_missing_ids", set())
    nodes = [node for node in nodes if node is not None]
    ids = {node_id for node in nodes for node_id in node.path_ids}
    cache.update({node.pk: node for node in nodes})
    missing = ids - cache.keys() - missing_ids
    if missing:
        cache.update({node.pk: node for node in CustomProductNode.all_objects.filter(pk__in=missing)})
        missing_ids.update(missing - cache.keys())


def product_active(node, context):
    if node is None:
        return None
    prepare_product_nodes([node], context)
    cache = context["_version_product_nodes"]
    return not node.tree.deleted_at and not node.deleted_at and node.tree.is_active and node.is_active and not any(
        ancestor_id in cache and (not cache[ancestor_id].is_active or cache[ancestor_id].deleted_at)
        for ancestor_id in node.path_ids[:-1]
    )


def product_path(node, context):
    if node is None:
        return []
    prepare_product_nodes([node], context)
    return custom_node_path_payload(node, nodes_by_id=context["_version_product_nodes"])


def product_summary(node, context):
    return custom_product_summary_payload(node, effective_active=product_active(node, context))


def archive_payload(branch, context=None):
    return archive_ownership(context).payload(branch)


def archive_path(branch, context=None):
    return archive_payload(branch, context)["productPath"]
