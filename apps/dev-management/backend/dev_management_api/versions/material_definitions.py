"""Archive-product defaults and synchronization."""
from uuid import uuid4

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from .models import MaterialDefinition as Definition, VersionBranch as Branch, VersionMainPermissionPolicy as Policy
from .main_access import main_access, user_id
from .main_permissions import locked_management, require_configuration, organization
from ..attachments.models import DevelopmentMaterialWorkspace as Workspace
from ..catalogs.product_archive_client import fetch_product_catalog, ProductCatalogError
from ..shared.audit import record_audit_change
from ..shared.exceptions import DomainError
from ..shared.material_areas import material_area

INITIALIZER = "system-initialization"


def require_manager(request):
    # Configuration authority is deliberately separate from system/content authority.
    management = locked_management()
    if user_id(request) not in management.managers:
        raise DomainError("仅统一权限管理员可维护默认主干和资料夹", code="HTTP_403", status_code=403)
    return management


def revision(row, expected):
    if type(expected) is not int or expected != row.revision:
        raise DomainError("配置已发生变化，请重新加载并核对，草稿可继续保留", code="REVISION_CONFLICT", status_code=409)


def products():
    try:
        return fetch_product_catalog()["items"]
    except ProductCatalogError as exc:
        raise DomainError(str(exc), code=exc.code, status_code=exc.status_code) from exc


def roots(definition):
    return Branch.objects.filter(default_main_kind=definition.pk, deleted_at__isnull=True)


def workspaces(definition):
    return Workspace.objects.filter(definition=definition, deleted_at__isnull=True)


def snapshot(row, request):
    policy = Policy.objects.filter(pk=row.pk).first()
    flags = main_access(request).get(row.pk, {})
    return {"id": row.pk, "mainKind": row.pk, "name": row.name, "kind": row.kind,
            "materialArea": row.material_area, "sortOrder": row.sort_order, "isActive": row.is_active,
            "revision": row.revision, "accessRevision": policy.revision if policy else 0,
            "readers": policy.readers if policy else [], "writers": policy.writers if policy else [],
            "canEditAccess": flags.get("manage", False),
            "productCount": (roots(row).count() if row.kind == "main" else workspaces(row).count())}


def list_definitions(request):
    require_configuration(request)
    from .main_permissions import management_snapshot
    management = locked_management() if transaction.get_connection().in_atomic_block else None
    if management is None:
        from .models import VersionMainPermissionManagement
        management = VersionMainPermissionManagement.objects.filter(key="default_mains").first()
    return {"items": [snapshot(row, request) for row in Definition.objects.filter(deleted_at__isnull=True)],
            "capabilities": {"delete": True},
            "catalogRevision": management.revision if management else 0,
            "canManageDefinitions": bool(management and user_id(request) in management.managers),
            "management": management_snapshot(management, request)}


def clean_name(value):
    from ..development_materials.services import clean_name as clean
    return clean(value)


def unique_name(row):
    if Definition.objects.filter(material_area=row.material_area, name=row.name, deleted_at__isnull=True).exclude(pk=row.pk).exists():
        raise DomainError("同一资料区已有同名默认项", code="MATERIAL_DEFINITION_NAME_EXISTS", status_code=409)


def conflict(items):
    if items:
        error = DomainError("部分产品存在同名或非空默认项，请先处理冲突后重试", code="MATERIAL_DEFINITION_CONFLICT", status_code=409)
        error.conflicts = items
        raise error


def descendants(root):
    result, pending = {root.pk}, {root.pk}
    while pending:
        pending = set(Branch.objects.filter(parent_branch_id__in=pending).values_list("pk", flat=True)) - result
        result.update(pending)
    return result


def lock_product_mains(identity):
    # A local main may be renamed while global validation checks its name.
    # Lock the complete sibling namespace, including independent/inactive mains.
    return list(Branch.objects.select_for_update().filter(product_source="archive", product_archive_id=identity,
                    branch_type="main", deleted_at__isnull=True).order_by("pk"))


def sync_existing(row):
    """All validations precede updates; caller holds the management/definition locks."""
    conflicts = []
    from ..development_materials.services import lock_catalog
    ids = roots(row).values_list("product_archive_id", flat=True) if row.kind == "main" else (int(key.split(":")[1]) for key in workspaces(row).values_list("product_key", flat=True))
    for identity in sorted(set(ids)):
        lock_catalog(("archive", identity), expose_legacy=False)
        if row.kind == "main":
            lock_product_mains(identity)
    if row.kind == "main":
        instances = list(roots(row).select_for_update().order_by("pk"))
        for item in instances:
            if item.status == "active" and Branch.objects.filter(product_source="archive", product_archive_id=item.product_archive_id,
                    branch_type="main", material_area=row.material_area, name=row.name, status="active", deleted_at__isnull=True).exclude(pk=item.pk).exists():
                conflicts.append({"productArchiveId": item.product_archive_id, "name": row.name})
        conflict(conflicts)
        for item in instances:
            Branch.objects.filter(pk__in=descendants(item)).update(material_area=row.material_area)
            Branch.objects.filter(pk=item.pk).update(name=row.name, updated_at=timezone.now())
    else:
        instances = list(workspaces(row).select_for_update().order_by("product_key", "pk"))
        for item in instances:
            if Workspace.objects.filter(product_key=item.product_key, material_area=row.material_area,
                                        name=row.name, deleted_at__isnull=True).exclude(pk=item.pk).exists():
                conflicts.append({"productArchiveId": int(item.product_key.split(":")[1]), "name": row.name})
        conflict(conflicts)
        for item in instances:
            item.material_area, item.name, item.sort_order = row.material_area, row.name, row.sort_order
            item.revision += 1
            item.save(update_fields=["material_area", "name", "sort_order", "revision", "updated_at"])


def next_order(area):
    highest = Definition.objects.filter(material_area=area, deleted_at__isnull=True).aggregate(value=Max("sort_order"))["value"]
    return (highest if highest is not None else -1) + 1


def compact_order(area):
    for index, definition in enumerate(Definition.objects.select_for_update().filter(material_area=area, deleted_at__isnull=True).order_by("sort_order", "key")):
        if definition.sort_order == index:
            continue
        definition.sort_order = index
        definition.revision += 1
        definition.save(update_fields=["sort_order", "revision", "updated_at"])
        workspaces(definition).update(sort_order=index)


def initialize_definition(row, product, request_id=""):
    """Used by POST and the existing catalog worker, never by a read endpoint."""
    if not row.is_active or row.deleted_at is not None:
        return 0
    identity = product["productArchiveId"]
    from ..development_materials.services import lock_catalog
    lock_catalog(("archive", identity), expose_legacy=False)
    if row.kind == "main":
        lock_product_mains(identity)
        if roots(row).filter(product_archive_id=identity).exists():
            return 0
        collision = Branch.objects.filter(product_archive_id=identity, product_source="archive", branch_type="main",
            name=row.name, material_area=row.material_area, status="active", deleted_at__isnull=True).exists()
        conflict([{"productArchiveId": identity, "name": row.name}] if collision else [])
        from ..shared.services import public_no
        from .default_branches import _record_initialization_audit
        item = Branch.objects.create(branch_no=public_no("B"), name=row.name, branch_type="main", default_main_kind=row.pk,
            material_area=row.material_area, product_source="archive", product_archive_id=identity,
            product_domain_name=product.get("productDomain", ""), product_category_a_name=product.get("categoryA", ""),
            product_category_b_name=product.get("categoryB", ""), product_name_snapshot=product.get("name", ""),
            product_kingdee_code_snapshot=product.get("kingdeeCode", ""), created_by_user_id=INITIALIZER)
        _record_initialization_audit(item, request_id)
    else:
        from ..development_materials.services import lock_catalog
        lock_catalog(("archive", identity), expose_legacy=False)
        key = f"archive:{identity}"
        if workspaces(row).filter(product_key=key).exists():
            return 0
        conflict([{"productArchiveId": identity, "name": row.name}] if Workspace.objects.filter(
            product_key=key, material_area=row.material_area, name=row.name, deleted_at__isnull=True).exists() else [])
        item = Workspace.objects.create(product_key=key, kind="collection", definition=row, name=row.name,
            material_area=row.material_area, sort_order=row.sort_order, created_by_user_id=INITIALIZER)
        from ..audit.models import AuditLog
        AuditLog.objects.create(object_type="material_collection", object_id=str(item.pk), object_label_snapshot=row.name,
            action="create", summary=row.name, actor_user_id=INITIALIZER, actor_name_snapshot="系统初始化",
            after_values={"id": item.pk, "definitionId": row.pk, "productKey": key, "materialArea": row.material_area}, request_id=request_id[:128])
    return 1


def set_policy(request, row, data):
    if not any(key in data for key in ("readers", "writers")):
        return
    if not all(key in data for key in ("readers", "writers")):
        raise DomainError("请提交完整读写名单")
    _, employees, org_revision = organization()
    if data.get("orgRevision") != org_revision:
        raise DomainError("组织架构已变化，请重新加载并核对", code="ORG_REVISION_CONFLICT", status_code=409)
    valid = {str(item.get("userId") or item.get("id")) for item in employees
             if item.get("active", True) is not False and item.get("isActive", True) is not False}
    values = {}
    for field in ("readers", "writers"):
        if not isinstance(data[field], list) or any(not isinstance(value, str) or value not in valid for value in data[field]):
            raise DomainError("名单包含无效或已离职员工", code="INVALID_MAIN_PERMISSION_EMPLOYEE")
        values[field] = sorted(set(data[field]))
    policy, _ = Policy.objects.select_for_update().get_or_create(pk=row.pk)
    policy.readers, policy.writers = values["readers"], values["writers"]
    policy.revision += 1
    policy.save()


@transaction.atomic
def create_definition(request, data):
    management = require_manager(request)
    revision(management, data.get("catalogRevision"))
    if data.get("kind") not in ("main", "collection"):
        raise DomainError("请选择默认主干或默认资料夹")
    row = Definition(key=uuid4().hex, kind=data["kind"], name=clean_name(data.get("name")),
                     material_area=material_area(data, "production"), created_by_user_id=user_id(request), updated_by_user_id=user_id(request))
    unique_name(row)
    row.sort_order = next_order(row.material_area)
    row.save()
    set_policy(request, row, data)
    source = products()
    for product in source:
        initialize_definition(row, product)
    management.revision += 1
    management.save()
    after = snapshot(row, request)
    record_audit_change(request, object_type="material_definition", object_id=row.pk, action="create", summary=row.name, after=after)
    return {"ok": True, "item": after, "catalogRevision": management.revision}


@transaction.atomic
def update_definition(request, identity, data):
    management = require_manager(request)
    row = Definition.objects.select_for_update().filter(pk=identity, deleted_at__isnull=True).first()
    if not row:
        raise DomainError("默认项不存在", code="HTTP_404", status_code=404)
    revision(row, data.get("revision"))
    if "kind" in data and data["kind"] != row.kind:
        raise DomainError("主干和资料夹类型创建后不能互转", code="MATERIAL_DEFINITION_KIND_IMMUTABLE", status_code=409)
    before = snapshot(row, request)
    row.name = clean_name(data.get("name", row.name))
    target_area = material_area(data, row.material_area)
    if target_area != row.material_area:
        row.sort_order = next_order(target_area)
    row.material_area = target_area
    if "isActive" in data:
        if type(data["isActive"]) is not bool:
            raise DomainError("启停状态无效")
        row.is_active = data["isActive"]
    changed = row.name != before["name"] or row.material_area != before["materialArea"] or row.is_active != before["isActive"]
    if changed and data.get("confirmed") is not True:
        raise DomainError("请确认此次修改影响的产品", code="MATERIAL_DEFINITION_CONFIRM_REQUIRED", status_code=409)
    unique_name(row)
    sync_existing(row)
    set_policy(request, row, data)
    if row.is_active:
        for product in products():
            initialize_definition(row, product)
    row.revision += 1
    row.updated_by_user_id = user_id(request)
    row.save()
    if before["materialArea"] != row.material_area:
        compact_order(before["materialArea"])
    management.revision += 1
    management.save()
    after = snapshot(row, request)
    record_audit_change(request, object_type="material_definition", object_id=row.pk, action="update", summary=row.name, before=before, after=after)
    return {"ok": True, "item": after, "catalogRevision": management.revision}


@transaction.atomic
def reorder(request, data):
    management = require_manager(request)
    revision(management, data.get("catalogRevision"))
    area = material_area(data, "production")
    rows = list(Definition.objects.select_for_update().filter(material_area=area, deleted_at__isnull=True))
    ids = data.get("ids")
    if not isinstance(ids, list) or any(not isinstance(value, str) for value in ids) or len(ids) != len(set(ids)) or set(ids) != {row.pk for row in rows}:
        raise DomainError("请提交包含已停用项的完整同区顺序", code="MATERIAL_DEFINITION_ORDER_CONFLICT", status_code=409)
    for row in rows:
        row.sort_order = ids.index(row.pk)
        row.revision += 1
        row.save()
        workspaces(row).update(sort_order=row.sort_order)
    management.revision += 1
    management.save()
    record_audit_change(request, object_type="material_definition", object_id="order", action="update", summary="默认项排序", after={"materialArea": area, "ids": ids})
    return list_definitions(request)


@transaction.atomic
def delete_definition(request, identity, data):
    """Remove unused defaults atomically, retaining their identity, ACL and history."""
    from .models import VersionLog
    from ..development_materials.services import lock_catalog

    management = require_manager(request)
    row = Definition.objects.select_for_update().filter(pk=identity, deleted_at__isnull=True).first()
    if row is None:
        raise DomainError("默认项不存在或已删除", code="HTTP_404", status_code=404)
    revision(row, data.get("revision"))
    revision(management, data.get("catalogRevision"))
    if data.get("confirmed") is not True:
        raise DomainError("请确认删除默认项及所有产品中的空入口", code="MATERIAL_DEFINITION_DELETE_CONFIRM_REQUIRED", status_code=409)
    before = snapshot(row, request)
    root_ids = list(roots(row).values_list("pk", flat=True))
    workspace_ids = list(workspaces(row).values_list("pk", flat=True))
    product_ids = set(roots(row).values_list("product_archive_id", flat=True))
    product_ids.update(int(key.split(":")[1]) for key in workspaces(row).values_list("product_key", flat=True))
    for product_id in sorted(product_ids):
        lock_catalog(("archive", product_id), expose_legacy=False)
    mains = list(Branch.objects.select_for_update().filter(pk__in=root_ids).order_by("pk"))
    collections = list(Workspace.objects.select_for_update().filter(pk__in=workspace_ids).order_by("pk"))
    conflicts = []
    for item in mains:
        tree = descendants(item)
        counts = {"branchCount": Branch.objects.filter(pk__in=tree, deleted_at__isnull=True).exclude(pk=item.pk).count(),
                  "versionCount": VersionLog.objects.filter(branch_id__in=tree, deleted_at__isnull=True).count()}
        if any(counts.values()):
            conflicts.append({"productArchiveId": item.product_archive_id, "name": row.name, **counts})
    for item in collections:
        counts = {"folderCount": item.folders.filter(deleted_at__isnull=True).count(), "fileCount": item.files.count()}
        if any(counts.values()):
            conflicts.append({"productArchiveId": int(item.product_key.split(":")[1]), "name": row.name, **counts})
    if conflicts:
        error = DomainError("默认项仍有版本、分支、目录或文件，请先清理内容，或使用停用保留资料", code="MATERIAL_DEFINITION_NOT_EMPTY", status_code=409)
        error.conflicts = conflicts
        raise error
    now = timezone.now()
    for item in mains:
        Branch.objects.filter(pk=item.pk).update(deleted_at=now, updated_at=now)
        record_audit_change(request, object_type="version_branch", object_id=item.pk, action="delete",
                            summary=item.name, before={"id": item.pk, "definitionId": row.pk, "name": item.name})
    for item in collections:
        item.deleted_at, item.updated_by_user_id = now, user_id(request)
        item.revision += 1
        item.save(update_fields=["deleted_at", "updated_by_user_id", "revision", "updated_at"])
        record_audit_change(request, object_type="material_collection", object_id=item.pk, action="delete",
                            summary=item.name, before={"id": item.pk, "definitionId": row.pk, "name": item.name})
    row.deleted_at, row.is_active, row.updated_by_user_id = now, False, user_id(request)
    row.revision += 1
    row.save(update_fields=["deleted_at", "is_active", "updated_by_user_id", "revision", "updated_at"])
    compact_order(row.material_area)
    management.revision += 1
    management.save()
    result = {"ok": True, "deleted": True, "definitionId": row.pk, "deletedProductCount": len(mains) + len(collections),
              "catalogRevision": management.revision}
    record_audit_change(request, object_type="material_definition", object_id=row.pk, action="delete",
                        summary=row.name, before=before, after=result)
    return result
