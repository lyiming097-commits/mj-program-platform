from __future__ import annotations

import io
import hashlib
import json
from datetime import date
from uuid import uuid4

from django.core.files.storage import default_storage
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from .models import CustomProductNode, CustomProductTree
from ..shared.audit import record_audit_change
from ..shared.exceptions import DomainError
from ..shared.services import actor_id, public_no


CUSTOM_PRODUCT_MAX_COVER_BYTES = 30 * 1024 * 1024
CUSTOM_PRODUCT_MAX_COVER_PIXELS = 50_000_000
CUSTOM_PRODUCT_IMAGE_FORMATS = {
    "JPEG": "image/jpeg",
    "PNG": "image/png",
    "WEBP": "image/webp",
    "GIF": "image/gif",
}


def custom_node_path(node: CustomProductNode) -> list[CustomProductNode]:
    ids = node.path_ids
    if not ids:
        return []
    # Historical business records retain their complete path after catalog deletion.
    rows = {item.pk: item for item in CustomProductNode.all_objects.filter(pk__in=ids)}
    return [rows[node_id] for node_id in ids if node_id in rows]


def custom_node_path_payload(node: CustomProductNode, *, nodes_by_id=None) -> list[dict]:
    path = custom_node_path(node) if nodes_by_id is None else [
        nodes_by_id[node_id] for node_id in node.path_ids if node_id in nodes_by_id
    ]
    return [
        {
            "id": item.pk,
            "name": item.name,
            "kind": item.kind,
            "levelLabel": item.level_label,
            "active": item.is_active and item.deleted_at is None,
        }
        for item in path
    ]


def custom_product_summary_payload(node: CustomProductNode | None, *, effective_active=None) -> dict | None:
    if node is None or node.kind != CustomProductNode.KIND_PRODUCT:
        return None
    has_cover = bool(node.cover_storage_key)
    return {
        "id": node.pk,
        "customProductId": node.pk,
        "customTreeId": node.tree_id,
        "name": node.name,
        "abbreviation": node.abbreviation,
        "model": node.model,
        "internalCode": node.internal_code,
        "brand": node.brand,
        "lifecycle": node.lifecycle,
        "active": node.is_active and node.deleted_at is None,
        "effectiveActive": node.is_effectively_active if effective_active is None else effective_active,
        "hasCover": has_cover,
        "coverThumbnailUrl": (
            f"/api/dev-management/custom-product-nodes/{node.pk}/cover?variant=thumbnail"
            if has_cover else ""
        ),
        "coverPreviewUrl": (
            f"/api/dev-management/custom-product-nodes/{node.pk}/cover?variant=preview"
            if has_cover else ""
        ),
    }


def _locked_catalog_tree(tree_id):
    tree = CustomProductTree.objects.select_for_update().filter(pk=tree_id).first()
    if tree is None:
        raise DomainError("产品目录树不存在或已删除", code="CUSTOM_PRODUCT_TREE_NOT_FOUND", status_code=404)
    return tree


def lock_custom_catalog_nodes(node_ids):
    """Serialize catalog deletion and new references, locking trees before nodes."""
    locations = dict(CustomProductNode.objects.filter(pk__in=node_ids).values_list("pk", "tree_id"))
    trees = {tree.pk: tree for tree in CustomProductTree.objects.select_for_update().filter(
        pk__in=set(locations.values()),
    ).order_by("pk")}
    nodes = {}
    for node in CustomProductNode.objects.select_for_update().filter(pk__in=locations).order_by("pk"):
        if node.tree_id != locations[node.pk]:
            raise DomainError("产品目录已变化，请刷新后重试", code="CUSTOM_PRODUCT_MOVE_CONFLICT", status_code=409)
        if node.tree_id in trees:
            node.tree = trees[node.tree_id]
            nodes[node.pk] = node
    return nodes


def _locked_catalog_node(node_id, *, code="CUSTOM_SCOPE_NODE_NOT_FOUND"):
    node = lock_custom_catalog_nodes([node_id]).get(node_id)
    if node is None:
        raise DomainError("自定义归属节点不存在或已删除", code=code, status_code=404)
    return node


@transaction.atomic
def custom_product_snapshot(node_id) -> dict:
    try:
        normalized_id = int(node_id)
    except (TypeError, ValueError) as exc:
        raise DomainError("请选择有效的自定义产品", code="CUSTOM_PRODUCT_REQUIRED") from exc
    node = _locked_catalog_node(normalized_id, code="CUSTOM_PRODUCT_NOT_FOUND")
    if node is None or node.kind != CustomProductNode.KIND_PRODUCT:
        raise DomainError("自定义产品不存在", code="CUSTOM_PRODUCT_NOT_FOUND", status_code=404)
    if not node.is_effectively_active:
        raise DomainError("自定义产品或其上级目录已停用", code="CUSTOM_PRODUCT_INACTIVE", status_code=409)
    return {
        "product_source": "custom",
        "product_archive_id": None,
        "custom_product": node,
        "product_domain_name": "",
        "product_category_a_name": "",
        "product_category_b_name": "",
        "product_name_snapshot": node.name,
        "product_kingdee_code_snapshot": node.internal_code,
    }


@transaction.atomic
def custom_requirement_scope_snapshot(node_id, *, expected_product_type) -> dict:
    try:
        normalized_id = int(node_id)
    except (TypeError, ValueError) as exc:
        raise DomainError("请选择有效的自定义归属节点", code="CUSTOM_SCOPE_NODE_REQUIRED") from exc
    node = _locked_catalog_node(normalized_id)
    tree = node.tree
    if tree.product_type != expected_product_type:
        raise DomainError(
            "当前需求类型不能使用该产品目录树",
            code="CUSTOM_PRODUCT_TREE_TYPE_MISMATCH",
            status_code=409,
        )
    if not node.is_effectively_active:
        raise DomainError("自定义归属节点或其上级目录已停用", code="CUSTOM_SCOPE_NODE_INACTIVE", status_code=409)
    level = {
        CustomProductNode.KIND_DOMAIN: "customDomain",
        CustomProductNode.KIND_DIRECTORY: "customDirectory",
        CustomProductNode.KIND_PRODUCT: "customProduct",
    }[node.kind]
    return {
        "product_source": "custom",
        "product_scope_level": level,
        "custom_scope_node": node,
        "product_archive_id": None,
        "product_domain_name": "",
        "product_category_a_name": "",
        "product_category_b_name": "",
        "product_name_snapshot": node.name if node.kind == CustomProductNode.KIND_PRODUCT else "",
        "product_kingdee_code_snapshot": node.internal_code if node.kind == CustomProductNode.KIND_PRODUCT else "",
    }


def custom_tree_snapshot(tree: CustomProductTree) -> dict:
    return {
        "treeNo": tree.tree_no,
        "name": tree.name,
        "description": tree.description,
        "productType": tree.product_type,
        "sortOrder": tree.sort_order,
        "active": tree.is_active,
    }


def custom_tree_revision(tree, nodes):
    """Version the catalog structure, without writes or business-record timestamps."""
    payload = {
        "tree": [tree.pk, tree.name, tree.product_type, tree.sort_order, tree.is_active],
        "nodes": [
            [node.pk, node.tree_id, node.parent_id, node.name, node.kind, node.level_label,
             node.depth, node.path_key, node.sort_order, node.is_active]
            for node in sorted(nodes, key=lambda row: row.pk)
        ],
    }
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def custom_node_snapshot(node: CustomProductNode) -> dict:
    return {
        "tree": {"id": node.tree_id, "label": node.tree.name},
        "parentId": node.parent_id,
        "kind": node.kind,
        "name": node.name,
        "levelLabel": node.level_label,
        "depth": node.depth,
        "path": custom_node_path_payload(node),
        "sortOrder": node.sort_order,
        "active": node.is_active,
        "abbreviation": node.abbreviation,
        "model": node.model,
        "internalCode": node.internal_code,
        "brand": node.brand,
        "lifecycle": node.lifecycle,
        "hasCover": bool(node.cover_storage_key),
        "archiveLinks": [link.scope for link in node.archive_links.all()],
    }


class CustomProductTreeService:
    @staticmethod
    def tree_queryset(filters=None):
        filters = filters or {}
        queryset = CustomProductTree.objects.all()
        product_type = str(filters.get("productType") or "").strip()
        valid_product_types = {value for value, _label in CustomProductTree.PRODUCT_TYPE_CHOICES}
        if product_type and product_type not in valid_product_types:
            raise DomainError(
                "产品目录树适用类型无效",
                code="INVALID_CUSTOM_PRODUCT_TREE_TYPE",
            )
        if product_type:
            queryset = queryset.filter(product_type=product_type)
        if str(filters.get("includeInactive") or "").casefold() not in {"1", "true"}:
            queryset = queryset.filter(is_active=True)
        if filters.get("search"):
            queryset = queryset.filter(
                Q(name__icontains=filters["search"])
                | Q(description__icontains=filters["search"])
            )
        return queryset.order_by("sort_order", "name", "id")

    @classmethod
    @transaction.atomic
    def reorder_trees(cls, *, tree_ids, expected_ids, request):
        trees = list(
            CustomProductTree.objects.select_for_update().order_by("sort_order", "name", "id")
        )
        current_ids = [tree.pk for tree in trees]
        if current_ids != expected_ids or set(tree_ids) != set(current_ids):
            raise DomainError(
                "产品目录树列表或顺序已变化，请刷新后重试",
                code="CUSTOM_PRODUCT_TREE_ORDER_CONFLICT",
                status_code=409,
            )

        by_id = {tree.pk: tree for tree in trees}
        ordered = [by_id[tree_id] for tree_id in tree_ids]
        changed = []
        snapshots = {}
        updated_at = timezone.now()
        user_id = actor_id(request)
        for index, tree in enumerate(ordered):
            if tree.sort_order == index:
                continue
            snapshots[tree.pk] = custom_tree_snapshot(tree)
            tree.sort_order = index
            tree.updated_by_user_id = user_id
            tree.updated_at = updated_at
            changed.append(tree)
        if changed:
            CustomProductTree.objects.bulk_update(
                changed, ["sort_order", "updated_by_user_id", "updated_at"]
            )
            for tree in changed:
                record_audit_change(
                    request,
                    object_type="custom_product_tree",
                    object_id=tree.pk,
                    action="update",
                    summary=tree.name,
                    before=snapshots[tree.pk],
                    after=custom_tree_snapshot(tree),
                )
        return ordered

    @classmethod
    @transaction.atomic
    def reorder_nodes(cls, *, tree, parent_id, moved_node_id, node_ids, expected_ids, request):
        # Lock the parent as well as its children so new siblings cannot appear mid-reorder.
        tree = _locked_catalog_tree(tree.pk)
        if parent_id is not None:
            parent = CustomProductNode.objects.select_for_update().filter(pk=parent_id, tree=tree).first()
            if parent is None:
                raise DomainError("目标父节点不存在", code="CUSTOM_PRODUCT_PARENT_NOT_FOUND", status_code=404)
        nodes = list(
            CustomProductNode.objects.select_for_update()
            .filter(tree=tree, parent_id=parent_id)
            .order_by("sort_order", "name", "id")
        )
        current_ids = [node.pk for node in nodes]
        if current_ids != expected_ids or set(node_ids) != set(current_ids):
            raise DomainError(
                "同级节点列表或顺序已变化，请刷新后重试",
                code="CUSTOM_PRODUCT_NODE_ORDER_CONFLICT", status_code=409,
            )
        by_id = {node.pk: node for node in nodes}
        moved = by_id[moved_node_id]
        reorderable_kinds = {
            CustomProductNode.KIND_DOMAIN,
            CustomProductNode.KIND_DIRECTORY,
            CustomProductNode.KIND_PRODUCT,
        }
        if moved.kind not in reorderable_kinds:
            raise DomainError("仅产品域、目录或产品可以拖动排序", code="CUSTOM_PRODUCT_NODE_ORDER_KIND")
        ordered = [by_id[node_id] for node_id in node_ids]
        if ([node_id for node_id in node_ids if node_id != moved_node_id]
              != [node_id for node_id in current_ids if node_id != moved_node_id]):
            raise DomainError("一次只能移动一个节点", code="CUSTOM_PRODUCT_NODE_ORDER_MULTIPLE")

        changed = []
        snapshots = {}
        updated_at = timezone.now()
        user_id = actor_id(request)
        for index, node in enumerate(ordered):
            if node.sort_order == index:
                continue
            snapshots[node.pk] = custom_node_snapshot(node)
            node.sort_order = index
            node.updated_by_user_id = user_id
            node.updated_at = updated_at
            changed.append(node)
        if changed:
            CustomProductNode.objects.bulk_update(
                changed, ["sort_order", "updated_by_user_id", "updated_at"]
            )
            for node in changed:
                record_audit_change(
                    request,
                    object_type="custom_product_node",
                    object_id=node.pk,
                    action="update",
                    summary=node.name,
                    before=snapshots[node.pk],
                    after=custom_node_snapshot(node),
                )
        return ordered

    @staticmethod
    def node_queryset(tree, filters=None):
        filters = filters or {}
        queryset = tree.nodes.select_related("tree", "parent")
        if str(filters.get("includeInactive") or "").casefold() not in {"1", "true"}:
            queryset = queryset.filter(is_active=True)
        if filters.get("kind"):
            queryset = queryset.filter(kind=filters["kind"])
        if filters.get("search"):
            value = str(filters["search"]).strip()
            queryset = queryset.filter(
                Q(name__icontains=value)
                | Q(abbreviation__icontains=value)
                | Q(model__icontains=value)
                | Q(internal_code__icontains=value)
                | Q(brand__icontains=value)
            )
        return queryset.order_by("depth", "sort_order", "name", "id")

    @staticmethod
    def _clean_name(data):
        if "name" not in data:
            return
        data["name"] = str(data["name"] or "").strip()
        if not data["name"]:
            raise DomainError("名称不能为空", code="CUSTOM_PRODUCT_NAME_REQUIRED")

    @classmethod
    @transaction.atomic
    def create_tree(cls, *, data, request):
        cls._clean_name(data)
        data.setdefault("tree_no", public_no("CPT"))
        data["description"] = str(data.get("description") or "").strip()
        data["created_by_user_id"] = actor_id(request)
        data["updated_by_user_id"] = actor_id(request)
        tree = CustomProductTree.objects.create(**data)
        record_audit_change(
            request,
            object_type="custom_product_tree",
            object_id=tree.pk,
            action="create",
            summary=tree.name,
            after=custom_tree_snapshot(tree),
        )
        return tree

    @classmethod
    @transaction.atomic
    def update_tree(cls, *, tree, data, request):
        from ..requirements.archive_classification import lock_archive_classification, reconcile_removed_scopes
        from .models import SoftwareProductArchiveLink
        lock_archive_classification()
        tree = _locked_catalog_tree(tree.pk)
        removed = list(SoftwareProductArchiveLink.objects.filter(product__tree=tree).values_list("scope", flat=True)) if (
            tree.product_type == "software" and data.get("product_type", tree.product_type) != "software"
        ) else []
        cls._clean_name(data)
        before = custom_tree_snapshot(tree)
        for field in ("name", "description", "product_type", "sort_order"):
            if field in data:
                setattr(tree, field, data[field])
        tree.updated_by_user_id = actor_id(request)
        tree.save()
        if removed:
            SoftwareProductArchiveLink.objects.filter(product__tree=tree).delete()
            reconcile_removed_scopes(removed, request)
        record_audit_change(
            request,
            object_type="custom_product_tree",
            object_id=tree.pk,
            action="update",
            summary=tree.name,
            before=before,
            after=custom_tree_snapshot(tree),
        )
        return tree

    @staticmethod
    def _subtree_ids(node):
        prefix = node.path_key or f"/{node.pk}/"
        return list(
            CustomProductNode.all_objects.select_for_update().filter(tree=node.tree)
            .filter(Q(pk=node.pk) | Q(path_key__startswith=prefix))
            .order_by("pk")
            .values_list("pk", flat=True)
        )

    @staticmethod
    def _reference_counts(node_ids, *, include_deleted=True):
        from ..projects.models import DevelopmentProject
        from ..requirements.models import DevelopmentRequirement
        from ..software_defects.models import SoftwareDefect
        from ..versions.models import VersionBranch
        from ..attachments.models import DevelopmentMaterialFolder, DevelopmentMaterialAttachment, DevelopmentMaterialWorkspace

        queries = {
            "requirements": (DevelopmentRequirement.all_objects if include_deleted else DevelopmentRequirement.objects)
            .filter(custom_scope_node_id__in=node_ids),
            "software_defects": (SoftwareDefect.all_objects if include_deleted else SoftwareDefect.objects)
            .filter(custom_scope_node_id__in=node_ids),
            "projects": DevelopmentProject.objects.filter(
                Q(custom_product_id__in=node_ids) | Q(product_links__custom_product_id__in=node_ids),
            ).distinct(),
            "versions": VersionBranch.objects.filter(custom_product_id__in=node_ids),
            "development_materials": DevelopmentMaterialFolder.objects.filter(custom_product_id__in=node_ids),
        }
        counts = {
            key: (query if include_deleted else query.filter(deleted_at__isnull=True)).count()
            for key, query in queries.items()
        }
        counts["development_materials"] += DevelopmentMaterialAttachment.objects.filter(
            workspace__product_key__in=[f"custom:{pk}" for pk in node_ids], folder__isnull=True,
        ).count()
        collections = DevelopmentMaterialWorkspace.objects.filter(
            product_key__in=[f"custom:{pk}" for pk in node_ids],
        ).exclude(name="")
        if not include_deleted:
            collections = collections.filter(deleted_at__isnull=True)
        counts["development_materials"] += collections.count()
        return counts

    @staticmethod
    def _soft_delete_nodes(node_ids, request):
        now = timezone.now()
        CustomProductNode.objects.filter(pk__in=node_ids).update(
            deleted_at=now, updated_at=now, updated_by_user_id=actor_id(request),
        )
        return now

    @classmethod
    @transaction.atomic
    def delete_tree(cls, *, tree, request):
        from ..requirements.archive_classification import lock_archive_classification, reconcile_removed_scopes, software_links
        from .models import SoftwareProductArchiveLink
        lock_archive_classification()
        tree = _locked_catalog_tree(tree.pk)
        removed = list(software_links().filter(product__tree=tree).values_list("scope", flat=True))
        node_ids = list(CustomProductNode.all_objects.select_for_update().filter(tree=tree)
                        .order_by("pk").values_list("pk", flat=True))
        counts = cls._reference_counts(node_ids, include_deleted=False)
        if any(counts.values()):
            raise DomainError(
                "自定义产品树仍有未删除的需求、项目、版本线、开发资料或资料夹引用，请先解除引用或停用",
                code="CUSTOM_PRODUCT_TREE_REFERENCED",
                status_code=409,
            )
        snapshot = custom_tree_snapshot(tree)
        tree_id = tree.pk
        tree_name = tree.name
        historical = any(cls._reference_counts(node_ids).values())
        if historical:
            now = cls._soft_delete_nodes(node_ids, request)
            tree.deleted_at = now
            tree.updated_by_user_id = actor_id(request)
            tree.save(update_fields=["deleted_at", "updated_by_user_id", "updated_at"])
            SoftwareProductArchiveLink.objects.filter(product_id__in=node_ids).delete()
        else:
            storage_keys = list(
                CustomProductNode.all_objects.filter(pk__in=node_ids).exclude(cover_storage_key="")
                .values_list("cover_storage_key", flat=True)
            )
            tree.delete()
            transaction.on_commit(lambda: [default_storage.delete(key) for key in storage_keys if default_storage.exists(key)])
        reconcile_removed_scopes(removed, request)
        record_audit_change(
            request,
            object_type="custom_product_tree",
            object_id=tree_id,
            action="delete",
            summary=tree_name,
            before=snapshot,
            after={"deletionMode": "soft" if historical else "permanent"},
        )

    @classmethod
    @transaction.atomic
    def set_tree_active(cls, *, tree, active, request):
        tree = _locked_catalog_tree(tree.pk)
        before = custom_tree_snapshot(tree)
        tree.is_active = bool(active)
        tree.updated_by_user_id = actor_id(request)
        tree.save(update_fields=["is_active", "updated_by_user_id", "updated_at"])
        record_audit_change(
            request,
            object_type="custom_product_tree",
            object_id=tree.pk,
            action="activate" if active else "deactivate",
            summary=tree.name,
            before=before,
            after=custom_tree_snapshot(tree),
        )
        return tree

    @classmethod
    def _validate_node_shape(cls, *, tree, kind, parent):
        if not tree.is_active:
            raise DomainError("自定义产品树已停用", code="CUSTOM_PRODUCT_TREE_INACTIVE", status_code=409)
        if parent is None:
            if kind != CustomProductNode.KIND_DOMAIN:
                raise DomainError("第一层只能创建产品域", code="CUSTOM_PRODUCT_ROOT_DOMAIN_REQUIRED")
            return
        if parent.tree_id != tree.pk:
            raise DomainError("父节点不属于当前产品树", code="CUSTOM_PRODUCT_CROSS_TREE")
        if not parent.is_effectively_active:
            raise DomainError("父节点或其上级目录已停用", code="CUSTOM_PRODUCT_PARENT_INACTIVE", status_code=409)
        if parent.kind == CustomProductNode.KIND_PRODUCT:
            raise DomainError("产品只能作为叶子节点", code="CUSTOM_PRODUCT_LEAF_ONLY", status_code=409)
        if kind == CustomProductNode.KIND_DOMAIN:
            raise DomainError("产品域只能位于第一层", code="CUSTOM_PRODUCT_DOMAIN_ROOT_ONLY")

    @staticmethod
    def _normalize_node_data(data, kind):
        normalized = {}
        for field in (
            "name", "level_label", "abbreviation", "model", "internal_code", "brand", "lifecycle"
        ):
            if field in data:
                normalized[field] = str(data[field] or "").strip()
        if "sort_order" in data:
            normalized["sort_order"] = int(data["sort_order"] or 0)
        if not normalized.get("name") and "name" in data:
            raise DomainError("节点名称不能为空", code="CUSTOM_PRODUCT_NODE_NAME_REQUIRED")
        if kind != CustomProductNode.KIND_PRODUCT:
            for field in ("abbreviation", "model", "internal_code", "brand", "lifecycle"):
                normalized[field] = ""
        return normalized

    @staticmethod
    def _raise_integrity_error(exc):
        message = str(exc).lower()
        if "internal_code" in message or "custom_product_code" in message:
            raise DomainError(
                "当前产品树内已存在相同内部编码",
                code="CUSTOM_PRODUCT_CODE_EXISTS",
                status_code=409,
            ) from exc
        raise DomainError(
            "同一父节点下已存在同名目录或产品",
            code="CUSTOM_PRODUCT_NODE_NAME_EXISTS",
            status_code=409,
        ) from exc

    @classmethod
    @transaction.atomic
    def create_node(cls, *, tree, data, request):
        from ..requirements.archive_classification import lock_archive_classification
        lock_archive_classification()
        tree = _locked_catalog_tree(tree.pk)
        archive_links = data.pop("archiveLinks", None)
        kind = data.pop("kind")
        parent_id = data.pop("parent_id", None)
        parent = None
        if parent_id:
            parent = CustomProductNode.objects.select_for_update().select_related("tree").filter(pk=parent_id).first()
            if parent is None:
                raise DomainError("父节点不存在", code="CUSTOM_PRODUCT_PARENT_NOT_FOUND", status_code=404)
        cls._validate_node_shape(tree=tree, kind=kind, parent=parent)
        normalized = cls._normalize_node_data(data, kind)
        normalized["created_by_user_id"] = actor_id(request)
        normalized["updated_by_user_id"] = actor_id(request)
        try:
            with transaction.atomic():
                node = CustomProductNode.objects.create(
                    tree=tree,
                    parent=parent,
                    kind=kind,
                    depth=0 if parent is None else parent.depth + 1,
                    **normalized,
                )
                node.path_key = f"{parent.path_key if parent else '/'}{node.pk}/"
                node.save(update_fields=["path_key", "updated_at"])
        except IntegrityError as exc:
            cls._raise_integrity_error(exc)
        if archive_links is not None:
            from .archive_links import save_links
            save_links(node, archive_links, request)
        record_audit_change(
            request,
            object_type="custom_product_node",
            object_id=node.pk,
            action="create",
            summary=node.name,
            after=custom_node_snapshot(node),
        )
        return node

    @classmethod
    @transaction.atomic
    def update_node(cls, *, node, data, request):
        from ..requirements.archive_classification import lock_archive_classification
        lock_archive_classification()
        archive_links = data.pop("archiveLinks", None)
        if any(field in data for field in ("kind", "tree", "tree_id", "parent")):
            raise DomainError("节点类型和父节点不能通过信息编辑修改", code="CUSTOM_PRODUCT_NODE_SHAPE_IMMUTABLE")
        node, parent = cls._lock_node_location(node, data.get("parent_id"))
        if "parent_id" in data and not (
            node.kind == CustomProductNode.KIND_PRODUCT
            and node.tree.product_type == CustomProductTree.PRODUCT_TYPE_SOFTWARE
        ):
            raise DomainError("只有软件产品可在信息编辑中修改归属目录", code="CUSTOM_PRODUCT_NODE_SHAPE_IMMUTABLE")
        before = custom_node_snapshot(node)
        normalized = cls._normalize_node_data(data, node.kind)
        for field, value in normalized.items():
            setattr(node, field, value)
        node.updated_by_user_id = actor_id(request)
        try:
            with transaction.atomic():
                if "parent_id" in data and data["parent_id"] != node.parent_id:
                    cls._move_node_locked(node=node, parent=parent, sort_order=None, request=request)
                else:
                    node.save()
        except IntegrityError as exc:
            cls._raise_integrity_error(exc)
        if archive_links is not None:
            from .archive_links import save_links
            save_links(node, archive_links, request)
        record_audit_change(
            request,
            object_type="custom_product_node",
            object_id=node.pk,
            action="update",
            summary=node.name,
            before=before,
            after=custom_node_snapshot(node),
        )
        return node

    @staticmethod
    def _lock_node_location(node, parent_id):
        """Lock trees before nodes, then reject a location changed while acquiring locks."""
        source_tree_id = CustomProductNode.objects.filter(pk=node.pk).values_list("tree_id", flat=True).first()
        if source_tree_id is None:
            raise DomainError("产品已删除，请刷新后重试", code="CUSTOM_PRODUCT_PARENT_NOT_FOUND", status_code=404)
        target_tree_id = None
        if parent_id is not None:
            target_tree_id = CustomProductNode.objects.filter(pk=parent_id).values_list("tree_id", flat=True).first()
            if target_tree_id is None:
                raise DomainError("目标父节点不存在", code="CUSTOM_PRODUCT_PARENT_NOT_FOUND", status_code=404)
        trees = {tree.pk: tree for tree in CustomProductTree.objects.select_for_update().filter(
            pk__in={source_tree_id, target_tree_id} - {None},
        ).order_by("pk")}
        rows = {row.pk: row for row in CustomProductNode.objects.select_for_update().filter(
            pk__in={node.pk, parent_id} - {None},
        ).order_by("pk")}
        current = rows.get(node.pk)
        parent = rows.get(parent_id)
        if current is None or (parent_id is not None and parent is None):
            raise DomainError("产品或目标目录已删除，请刷新后重试", code="CUSTOM_PRODUCT_PARENT_NOT_FOUND", status_code=404)
        if current.tree_id != source_tree_id or (parent and parent.tree_id != target_tree_id):
            raise DomainError("产品目录已变化，请刷新后重试", code="CUSTOM_PRODUCT_MOVE_CONFLICT", status_code=409)
        current.tree = trees[current.tree_id]
        if parent:
            parent.tree = trees[parent.tree_id]
        return current, parent

    @classmethod
    def _assert_business_relations_valid(cls, node_ids):
        from ..requirements.scopes import requirement_matches_product
        from ..versions.models import VersionRequirement
        from ..projects.models import ProjectSoftwareDefect
        from ..software_defects.scopes import software_defect_matches_product

        version_links = VersionRequirement.objects.select_related(
            "requirement__custom_scope_node__tree",
            "software_defect__custom_scope_node__tree",
            "version_log__branch__custom_product__tree",
        ).filter(
            Q(
                requirement__product_source="custom",
                requirement__custom_scope_node_id__in=node_ids,
            )
            | Q(
                software_defect__custom_scope_node_id__in=node_ids,
            )
            | Q(
                version_log__branch__product_source="custom",
                version_log__branch__custom_product_id__in=node_ids,
            )
        )
        if any(not (requirement_matches_product(link.requirement, link.version_log.branch) if link.requirement_id
                    else software_defect_matches_product(link.software_defect, link.version_log.branch)) for link in version_links):
            raise DomainError(
                "移动会使已有需求与版本的产品范围失配",
                code="CUSTOM_PRODUCT_MOVE_CONFLICT",
                status_code=409,
            )
        defect_links = ProjectSoftwareDefect.objects.select_related(
            "software_defect__custom_scope_node__tree",
            "project__custom_product__tree",
        ).filter(
            Q(software_defect__custom_scope_node_id__in=node_ids)
            | Q(project__product_source="custom", project__custom_product_id__in=node_ids)
            | Q(project__product_links__custom_product_id__in=node_ids)
        ).distinct().prefetch_related("project__product_links__custom_product__tree")
        if any(not software_defect_matches_product(link.software_defect, link.project) for link in defect_links):
            raise DomainError(
                "移动会使已有软件需求与项目的产品范围失配",
                code="CUSTOM_PRODUCT_MOVE_CONFLICT",
                status_code=409,
            )

    @classmethod
    @transaction.atomic
    def move_node(cls, *, node, parent_id, sort_order, request, placement=None, expected_tree_revision=None):
        node, parent = cls._lock_node_location(node, parent_id)
        if placement == "last":
            if node.kind not in {CustomProductNode.KIND_DIRECTORY, CustomProductNode.KIND_PRODUCT}:
                raise DomainError("只有目录或产品可以移入其他目录", code="CUSTOM_PRODUCT_MOVE_SOURCE_INVALID", status_code=409)
            if parent is None or parent.tree_id != node.tree_id:
                raise DomainError("只能移入同一产品树的产品域或目录", code="CUSTOM_PRODUCT_CROSS_TREE", status_code=409)
            if parent.kind == CustomProductNode.KIND_PRODUCT:
                raise DomainError("产品只能作为叶子节点", code="CUSTOM_PRODUCT_LEAF_ONLY", status_code=409)
            nodes = list(CustomProductNode.objects.filter(tree=node.tree))
            if custom_tree_revision(node.tree, nodes) != expected_tree_revision:
                raise DomainError("确认期间目录已变化，请刷新后重新移动", code="CUSTOM_PRODUCT_MOVE_STALE", status_code=409)
            if node.parent_id == parent_id:
                # The placement endpoint is exclusively an "move into" operation. A
                # drop back into the current parent is a harmless no-op, not a sort.
                cls._validate_node_shape(tree=node.tree, kind=node.kind, parent=parent)
                return node
        if node.parent_id == parent_id and (sort_order is None or node.sort_order == sort_order):
            return node
        before = custom_node_snapshot(node)
        source_siblings = []
        target_siblings = []
        sibling_before = {}
        descendant_before = {}
        if placement == "last":
            source_siblings = list(CustomProductNode.objects.filter(
                tree=node.tree, parent_id=node.parent_id,
            ).exclude(pk=node.pk).order_by("sort_order", "name", "id"))
            target_siblings = list(CustomProductNode.objects.filter(
                tree=node.tree, parent_id=parent_id,
            ).order_by("sort_order", "name", "id"))
            sibling_before = {
                row.pk: custom_node_snapshot(row)
                for row in [*source_siblings, *target_siblings]
            }
            descendants = CustomProductNode.objects.select_for_update().filter(
                tree=node.tree, path_key__startswith=node.path_key,
            ).exclude(pk=node.pk).order_by("depth", "id")
            descendant_before = {
                row.pk: custom_node_snapshot(row) for row in descendants
            }
            sort_order = len(target_siblings)
        cls._move_node_locked(node=node, parent=parent, sort_order=sort_order, request=request)
        if placement == "last":
            for descendant_id, before_values in descendant_before.items():
                descendant = CustomProductNode.objects.select_related("tree", "parent").get(pk=descendant_id)
                record_audit_change(
                    request,
                    object_type="custom_product_node",
                    object_id=descendant.pk,
                    action="update",
                    summary=descendant.name,
                    before=before_values,
                    after=custom_node_snapshot(descendant),
                )
            # Compact the source list and append to the target list independently.
            # Mixing these indexes would assign duplicate sort orders across parents.
            for siblings in (source_siblings, [*target_siblings, node]):
                for index, sibling in enumerate(siblings):
                    if sibling.sort_order == index:
                        continue
                    sibling.sort_order = index
                    sibling.updated_by_user_id = actor_id(request)
                    sibling.save(update_fields=["sort_order", "updated_by_user_id", "updated_at"])
                    if sibling.pk in sibling_before:
                        record_audit_change(
                            request, object_type="custom_product_node", object_id=sibling.pk,
                            action="update", summary=sibling.name,
                            before=sibling_before[sibling.pk], after=custom_node_snapshot(sibling),
                        )
        record_audit_change(
            request,
            object_type="custom_product_node",
            object_id=node.pk,
            action="move",
            summary=node.name,
            before=before,
            after=custom_node_snapshot(node),
        )
        return node

    @classmethod
    def _move_node_locked(cls, *, node, parent, sort_order, request):
        parent_id = parent.pk if parent else None
        if node.kind == CustomProductNode.KIND_DOMAIN and parent_id is not None:
            raise DomainError("产品域只能位于第一层", code="CUSTOM_PRODUCT_DOMAIN_ROOT_ONLY")
        if not node.tree.is_active:
            raise DomainError("自定义产品树已停用", code="CUSTOM_PRODUCT_TREE_INACTIVE", status_code=409)
        target_tree = parent.tree if parent else node.tree
        if target_tree.pk != node.tree_id and not (
            node.kind == CustomProductNode.KIND_PRODUCT
            and node.tree.product_type == target_tree.product_type == CustomProductTree.PRODUCT_TYPE_SOFTWARE
        ):
            raise DomainError("仅软件产品可跨软件目录树移动", code="CUSTOM_PRODUCT_CROSS_TREE", status_code=409)
        cls._validate_node_shape(tree=target_tree, kind=node.kind, parent=parent)
        if parent is not None and parent.path_key.startswith(node.path_key):
            raise DomainError("不能将节点移动到自身或后代节点下", code="CUSTOM_PRODUCT_MOVE_CYCLE", status_code=409)
        old_prefix = node.path_key
        new_prefix = f"{parent.path_key if parent else '/'}{node.pk}/"
        new_depth = 0 if parent is None else parent.depth + 1
        descendants = list(
            CustomProductNode.all_objects.select_for_update()
            .filter(tree=node.tree, path_key__startswith=old_prefix)
            .exclude(pk=node.pk)
            .order_by("depth", "id")
        )
        max_path_length = CustomProductNode._meta.get_field("path_key").max_length
        if (len(new_prefix) > max_path_length or any(
                len(new_prefix) + len(descendant.path_key) - len(old_prefix) > max_path_length
                for descendant in descendants)):
            raise DomainError("移动后的目录路径超出长度限制，请选择层级较浅的目录", code="CUSTOM_PRODUCT_PATH_TOO_LONG", status_code=409)
        depth_delta = new_depth - node.depth
        node.tree = target_tree
        node.parent = parent
        node.path_key = new_prefix
        node.depth = new_depth
        node.updated_by_user_id = actor_id(request)
        node.sort_order = int(sort_order if sort_order is not None else node.sort_order)
        try:
            with transaction.atomic():
                node.save()
        except IntegrityError as exc:
            cls._raise_integrity_error(exc)
        for descendant in descendants:
            descendant.path_key = f"{new_prefix}{descendant.path_key[len(old_prefix):]}"
            descendant.depth += depth_delta
            descendant.updated_by_user_id = actor_id(request)
            descendant.save(update_fields=["path_key", "depth", "updated_by_user_id", "updated_at"])
        node.refresh_from_db()
        cls._assert_business_relations_valid([node.pk, *(descendant.pk for descendant in descendants)])
        return node

    @classmethod
    @transaction.atomic
    def set_node_active(cls, *, node, active, request):
        node, _parent = cls._lock_node_location(node, None)
        if active and not node.tree.is_active:
            raise DomainError("请先恢复自定义产品树", code="CUSTOM_PRODUCT_TREE_INACTIVE", status_code=409)
        before = custom_node_snapshot(node)
        node.is_active = bool(active)
        node.updated_by_user_id = actor_id(request)
        node.save(update_fields=["is_active", "updated_by_user_id", "updated_at"])
        record_audit_change(
            request,
            object_type="custom_product_node",
            object_id=node.pk,
            action="activate" if active else "deactivate",
            summary=node.name,
            before=before,
            after=custom_node_snapshot(node),
        )
        return node

    @classmethod
    @transaction.atomic
    def delete_node(cls, *, node, request):
        from ..requirements.archive_classification import lock_archive_classification, reconcile_removed_scopes, software_links
        from .models import SoftwareProductArchiveLink
        lock_archive_classification()
        node, _parent = cls._lock_node_location(node, None)
        node_ids = cls._subtree_ids(node)
        removed = list(software_links().filter(product_id__in=node_ids).values_list("scope", flat=True))
        counts = cls._reference_counts(node_ids, include_deleted=False)
        if any(counts.values()):
            raise DomainError(
                "该节点或其子节点仍有未删除的需求、项目、版本线、开发资料或资料夹引用，请先解除引用或停用",
                code="CUSTOM_PRODUCT_NODE_REFERENCED",
                status_code=409,
            )
        before = custom_node_snapshot(node)
        node_id = node.pk
        node_name = node.name
        historical = any(cls._reference_counts(node_ids).values())
        if historical:
            cls._soft_delete_nodes(node_ids, request)
            SoftwareProductArchiveLink.objects.filter(product_id__in=node_ids).delete()
        else:
            storage_keys = list(
                CustomProductNode.all_objects.filter(pk__in=node_ids).exclude(cover_storage_key="")
                .values_list("cover_storage_key", flat=True)
            )
            node.delete()
            transaction.on_commit(lambda: [default_storage.delete(key) for key in storage_keys if default_storage.exists(key)])
        reconcile_removed_scopes(removed, request)
        record_audit_change(
            request,
            object_type="custom_product_node",
            object_id=node_id,
            action="delete",
            summary=node_name,
            before=before,
            after={"deletionMode": "soft" if historical else "permanent"},
        )

    @staticmethod
    def _validate_cover(uploaded_file):
        if uploaded_file is None:
            raise DomainError("请选择封面图片", code="CUSTOM_PRODUCT_COVER_REQUIRED")
        if int(uploaded_file.size or 0) > CUSTOM_PRODUCT_MAX_COVER_BYTES:
            raise DomainError("产品封面不能超过30MB", code="CUSTOM_PRODUCT_COVER_TOO_LARGE", status_code=413)
        try:
            from PIL import Image, UnidentifiedImageError

            with Image.open(uploaded_file) as image:
                image_format = str(image.format or "").upper()
                width, height = image.size
                image.verify()
            uploaded_file.seek(0)
        except (ImportError, OSError, UnidentifiedImageError, ValueError) as exc:
            raise DomainError("产品封面必须是有效的 JPEG、PNG、WEBP 或 GIF 图片", code="CUSTOM_PRODUCT_COVER_INVALID") from exc
        if image_format not in CUSTOM_PRODUCT_IMAGE_FORMATS:
            raise DomainError("不支持该封面图片格式", code="CUSTOM_PRODUCT_COVER_FORMAT_INVALID")
        if int(width) * int(height) > CUSTOM_PRODUCT_MAX_COVER_PIXELS:
            raise DomainError("产品封面像素不能超过5000万", code="CUSTOM_PRODUCT_COVER_PIXELS_EXCEEDED", status_code=413)
        return CUSTOM_PRODUCT_IMAGE_FORMATS[image_format]

    @classmethod
    @transaction.atomic
    def replace_cover(cls, *, node, uploaded_file, request):
        node, _parent = cls._lock_node_location(node, None)
        if node.kind != CustomProductNode.KIND_PRODUCT:
            raise DomainError("只有产品节点可以设置封面", code="CUSTOM_PRODUCT_COVER_PRODUCT_ONLY")
        content_type = cls._validate_cover(uploaded_file)
        suffix = {
            "image/jpeg": ".jpg",
            "image/png": ".png",
            "image/webp": ".webp",
            "image/gif": ".gif",
        }[content_type]
        key = f"dev-management/custom-products/{date.today():%Y/%m/%d}/{uuid4().hex}{suffix}"
        saved_key = default_storage.save(key, uploaded_file)
        before = custom_node_snapshot(node)
        old_key = node.cover_storage_key
        try:
            node.cover_storage_key = saved_key
            node.cover_original_name = str(uploaded_file.name or "cover")[:255]
            node.cover_content_type = content_type
            node.cover_size_bytes = int(uploaded_file.size or 0)
            node.updated_by_user_id = actor_id(request)
            node.save(update_fields=[
                "cover_storage_key", "cover_original_name", "cover_content_type",
                "cover_size_bytes", "updated_by_user_id", "updated_at",
            ])
        except Exception:
            default_storage.delete(saved_key)
            raise
        if old_key:
            transaction.on_commit(lambda: default_storage.delete(old_key) if default_storage.exists(old_key) else None)
        record_audit_change(
            request,
            object_type="custom_product_node",
            object_id=node.pk,
            action="update",
            summary=node.name,
            before=before,
            after=custom_node_snapshot(node),
        )
        return node

    @classmethod
    @transaction.atomic
    def delete_cover(cls, *, node, request):
        node, _parent = cls._lock_node_location(node, None)
        if not node.cover_storage_key:
            return node
        before = custom_node_snapshot(node)
        old_key = node.cover_storage_key
        node.cover_storage_key = ""
        node.cover_original_name = ""
        node.cover_content_type = ""
        node.cover_size_bytes = 0
        node.updated_by_user_id = actor_id(request)
        node.save(update_fields=[
            "cover_storage_key", "cover_original_name", "cover_content_type",
            "cover_size_bytes", "updated_by_user_id", "updated_at",
        ])
        transaction.on_commit(lambda: default_storage.delete(old_key) if default_storage.exists(old_key) else None)
        record_audit_change(
            request,
            object_type="custom_product_node",
            object_id=node.pk,
            action="update",
            summary=node.name,
            before=before,
            after=custom_node_snapshot(node),
        )
        return node

    @staticmethod
    def render_cover(node, variant):
        if not node.cover_storage_key or not default_storage.exists(node.cover_storage_key):
            raise DomainError("产品封面不存在", code="CUSTOM_PRODUCT_COVER_NOT_FOUND", status_code=404)
        if variant not in {"original", "thumbnail", "preview"}:
            raise DomainError("封面尺寸参数无效", code="CUSTOM_PRODUCT_COVER_VARIANT_INVALID")
        if variant == "original":
            return default_storage.open(node.cover_storage_key, "rb"), node.cover_content_type
        from PIL import Image, ImageOps

        target = (480, 360) if variant == "thumbnail" else (1600, 1200)
        with default_storage.open(node.cover_storage_key, "rb") as source:
            with Image.open(source) as opened:
                image = ImageOps.exif_transpose(opened)
                if image.mode not in {"RGB", "RGBA"}:
                    image = image.convert("RGBA" if "transparency" in image.info else "RGB")
                image.thumbnail(target, Image.Resampling.LANCZOS)
                output = io.BytesIO()
                if image.mode == "RGBA":
                    image.save(output, format="PNG", optimize=True)
                    content_type = "image/png"
                else:
                    image.save(output, format="JPEG", quality=86, optimize=True)
                    content_type = "image/jpeg"
                return output.getvalue(), content_type
