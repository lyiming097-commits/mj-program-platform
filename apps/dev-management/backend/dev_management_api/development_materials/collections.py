"""Named product document areas sharing the existing file manager."""
from django.db import transaction
from django.utils import timezone

from ..attachments.models import DevelopmentMaterialWorkspace as Workspace
from ..shared.audit import record_audit_change
from ..shared.exceptions import DomainError
from ..shared.services import actor_id
from .services import (allowed, clean_name, folder_snapshot,
                       file_payload, lock_workspace, product_scope, require_access,
                       validate_product, workspace_key, lock_catalog)
from ..shared.material_areas import material_area, require_independent_material_creation


def snapshot(row, request=None):
    return {
        "id": row.pk, "definitionId": row.definition_id, "definitionActive": row.definition.is_active if row.definition_id else True,
        "access": {"read": allowed(request, workspace=row), "write": allowed(request, write=True, workspace=row)} if request else {},
        "legacyDefault": row.kind == "development", "materialArea": row.material_area, "name": row.name, "revision": row.revision,
        "productKey": row.product_key, "sortOrder": row.sort_order,
        "createdAt": row.created_at.isoformat(), "updatedAt": row.updated_at.isoformat(),
        "folderCount": row.folders.filter(deleted_at__isnull=True).count(),
        "fileCount": row.files.filter(attachment__deleted_at__isnull=True).count(),
    }


def list_collections(request, data):
    require_access(request)
    scope = product_scope(data)
    validate_product(scope)
    rows = Workspace.objects.select_related("definition").filter(
        product_key=workspace_key(scope), material_area=material_area(data, "production"), deleted_at__isnull=True,
    ).exclude(name="").order_by("id")
    include_inactive = str(data.get("includeInactive", "false")).lower() == "true"
    return {"items": [snapshot(row, request) for row in rows if allowed(request, workspace=row)
                     and (not row.definition_id or row.definition.is_active or include_inactive)],
            "capabilities": {"read": True, "write": allowed(request, write=True)}}


def unique_name(scope, name, area, exclude=None):
    if Workspace.objects.filter(product_key=workspace_key(scope), material_area=area, name=name,
                                deleted_at__isnull=True).exclude(pk=exclude).exists():
        raise DomainError("当前产品中已存在同名资料夹", code="MATERIAL_COLLECTION_NAME_EXISTS", status_code=409)


@transaction.atomic
def create_collection(request, data):
    require_access(request, write=True, allow_defaults=False)
    scope = product_scope(data)
    area = material_area(data, "production")
    require_independent_material_creation(scope[0])
    validate_product(scope, write=True)
    # The permanent default workspace serializes collection names within the product.
    catalog = lock_catalog(scope)
    name = clean_name(data.get("name"))
    receipt = None
    if data.get("operationId"):
        from .file_manager import receipt as read_receipt
        key, digest, previous = read_receipt(catalog, request, data, ["create-collection", area, name])
        if previous is not None:
            row = Workspace.objects.filter(pk=previous["collection"]["id"], deleted_at__isnull=True).first()
            if row is None:
                raise DomainError("该资料夹已删除，请刷新后重新创建", code="MATERIAL_COLLECTION_NOT_FOUND", status_code=409)
            return {"ok": True, "collection": snapshot(row)}
        receipt = (key, digest)
    unique_name(scope, name, area)
    row = Workspace.objects.create(product_key=workspace_key(scope), material_area=area, kind="collection", name=name,
                                   sort_order=Workspace.objects.filter(product_key=workspace_key(scope), kind="collection").count(),
                                   created_by_user_id=actor_id(request), updated_by_user_id=actor_id(request))
    result = {"ok": True, "collection": snapshot(row)}
    record_audit_change(request, object_type="material_collection", object_id=row.pk,
                        action="create", summary=name, after=result["collection"])
    if receipt:
        from .file_manager import remember
        remember(catalog, request, *receipt, result)
    return result


def locked_collection(request, identity, data):
    require_access(request, write=True)
    scope = product_scope(data)
    validate_product(scope, write=True)
    lock_catalog(scope)
    row = lock_workspace(scope, collection_id=identity,
                         expected=data.get("expectedRevision"), require_revision=True, area=material_area(data, "production"))
    require_access(request, write=True, workspace=row)
    if row.definition_id:
        raise DomainError("受管资料夹请到版本主干读写权限的管理主干中维护", code="MATERIAL_DEFINITION_MANAGED", status_code=409)
    return scope, row


@transaction.atomic
def rename_collection(request, identity, data):
    scope, row = locked_collection(request, identity, data)
    before = snapshot(row)
    name = clean_name(data.get("name"))
    unique_name(scope, name, row.material_area, row.pk)
    row.name, row.updated_by_user_id = name, actor_id(request)
    row.revision += 1
    row.save(update_fields=["name", "updated_by_user_id", "updated_at", "revision"])
    after = snapshot(row)
    record_audit_change(request, object_type="material_collection", object_id=row.pk,
                        action="update", summary=name, before=before, after=after)
    return {"ok": True, "collection": after}


@transaction.atomic
def delete_collection(request, identity, data):
    from .file_manager import ensure_visible, remove_files
    _, row = locked_collection(request, identity, data)
    before = snapshot(row)
    if data.get("confirmed") is not True or ((before["folderCount"] or before["fileCount"])
                                             and data.get("confirmRecursive") is not True):
        raise DomainError("请确认删除资料夹及全部内容", code="MATERIAL_COLLECTION_DELETE_CONFIRM_REQUIRED", status_code=409)
    files = list(row.files.select_related("attachment"))
    from ..attachments.services import AttachmentService
    AttachmentService.lock_for_link_changes([link.attachment_id for link in files])
    ensure_visible(request, files)
    before["folders"] = [folder_snapshot(folder) for folder in row.folders.filter(deleted_at__isnull=True)]
    before["files"] = [file_payload(link) for link in files]
    remove_files(row.files.all())
    now = timezone.now()
    row.folders.filter(deleted_at__isnull=True).update(deleted_at=now, updated_at=now,
                                                    updated_by_user_id=actor_id(request))
    row.deleted_at, row.updated_by_user_id = now, actor_id(request)
    row.revision += 1
    row.save(update_fields=["deleted_at", "updated_by_user_id", "updated_at", "revision"])
    record_audit_change(request, object_type="material_collection", object_id=row.pk,
                        action="delete", summary=row.name, before=before)
    return {"ok": True, "deleted": True, "revision": row.revision,
            "deletedFolderCount": before["folderCount"], "deletedFileCount": before["fileCount"]}
