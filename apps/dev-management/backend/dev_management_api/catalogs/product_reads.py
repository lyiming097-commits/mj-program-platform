"""Response-local product paths and activity, shared by business list reads."""

from rest_framework import serializers

from .custom_product_service import custom_node_path_payload, custom_product_summary_payload
from .models import CustomProductNode


def prepare_product_nodes(nodes, context):
    cache = context.setdefault("_business_product_nodes", {})
    missing_ids = context.setdefault("_business_product_missing_ids", set())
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
    cache = context["_business_product_nodes"]
    return not node.tree.deleted_at and not node.deleted_at and node.tree.is_active and node.is_active and not any(
        ancestor_id in cache and (not cache[ancestor_id].is_active or cache[ancestor_id].deleted_at)
        for ancestor_id in node.path_ids[:-1]
    )


def product_path(node, context):
    if node is None:
        return []
    prepare_product_nodes([node], context)
    return custom_node_path_payload(node, nodes_by_id=context["_business_product_nodes"])


def product_summary(node, context):
    return custom_product_summary_payload(node, effective_active=product_active(node, context))


class ProductReadListSerializer(serializers.ListSerializer):
    def to_representation(self, data):
        items = list(data.all() if hasattr(data, "all") else data)
        prepare_product_nodes(
            (node for item in items for node in self.child.product_read_nodes(item)),
            self.context,
        )
        return super().to_representation(items)


class ProductReadMixin:
    resolve_archive_ownership = False
    prepare_business_product_nodes = True
    archive_ownership_excluded_fields = frozenset()

    def get_productIsDeleted(self, obj):
        from .archive_ownership import archive_ownership
        if getattr(obj, "product_source", "archive") == "custom":
            node = getattr(obj, "custom_scope_node", None)
            return bool(node.deleted_at or node.tree.deleted_at) if node is not None else None
        return archive_ownership(self.context).deleted(obj)

    def product_read_nodes(self, obj):
        for field in ("custom_scope_node", "custom_product"):
            if getattr(obj, f"{field}_id", None):
                return [getattr(obj, field)]
        return []

    def to_representation(self, instance):
        if self.prepare_business_product_nodes:
            prepare_product_nodes(self.product_read_nodes(instance), self.context)
        data = super().to_representation(instance)
        if self.resolve_archive_ownership:
            from .archive_ownership import archive_ownership
            if getattr(instance, "product_source", "archive") == "archive":
                payload = archive_ownership(self.context).payload(instance)
                if payload.get("productIsActive") is None:
                    payload.pop("productIsActive", None)
                data.update({key: value for key, value in payload.items()
                             if key not in self.archive_ownership_excluded_fields})
        return data
