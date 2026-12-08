"""Product-owned development documents, independent from version branches."""
from __future__ import annotations

from collections import defaultdict

from django.db import transaction, models
from django.utils import timezone

from ..access.permission_service import request_has_permission
from ..attachments.models import Attachment, DevelopmentMaterialAttachment, DevelopmentMaterialFolder as Folder, DevelopmentMaterialWorkspace
from ..attachments.services import AttachmentService
from ..catalogs import product_archive_client
from ..catalogs.custom_product_service import custom_product_snapshot
from ..catalogs.models import CustomProductNode
from ..shared.audit import record_audit_change
from ..shared.authentication import raw_request
from ..shared.exceptions import DomainError
from ..shared.material_areas import check_material_area, material_area as parse_material_area
from ..shared.integrations.org_client import AuthOrgClientError
from ..shared.services import actor_id
from ..versions.main_access import is_system_admin


def allowed(request, *, write=False, workspace=None):
    if workspace is not None and workspace.definition_id:
        from ..versions.main_access import main_access
        return main_access(request).get(workspace.definition_id, {}).get("write" if write else "read", False)
    if is_system_admin(request):
        return True
    try:
        return request_has_permission(raw_request(request), "version.manage" if write else "version.view")
    except AuthOrgClientError:
        return False


def require_access(request, *, write=False, workspace=None, allow_defaults=True):
    if write and workspace is not None and workspace.definition_id:
        # The request may have waited for a workspace lock after its initial
        # session check. Re-read and lock the policy instead of using cached ACL.
        from django.db import connection
        from ..versions.models import MaterialDefinition, VersionMainPermissionPolicy
        from ..versions.main_access import user_id
        policies = VersionMainPermissionPolicy.objects
        if connection.in_atomic_block:
            policies = policies.select_for_update()
        policy = policies.filter(pk=workspace.definition_id).first()
        if not policy or user_id(request) not in policy.writers:
            raise DomainError("没有资料夹编辑权限", code="DEVELOPMENT_MATERIAL_FORBIDDEN", status_code=403)
        if not MaterialDefinition.objects.filter(pk=workspace.definition_id, is_active=True, deleted_at__isnull=True).exists():
            raise DomainError("默认项已停用，只能查看历史内容", code="MATERIAL_DEFINITION_INACTIVE", status_code=409)
        return
    permitted = allowed(request, write=write, workspace=workspace)
    if workspace is None and allow_defaults:
        from ..versions.main_access import has_main_access
        permitted = permitted or has_main_access(request, "write" if write else "read")
    if not permitted:
        raise DomainError("没有资料夹编辑权限" if write else "没有资料夹查看权限", code="DEVELOPMENT_MATERIAL_FORBIDDEN", status_code=403)


def positive_id(value, label):
    if isinstance(value, bool):
        raise DomainError(f"{label}无效", code="DEVELOPMENT_MATERIAL_INVALID_ID")
    try:
        result = int(str(value))
    except (ValueError, TypeError) as exc:
        raise DomainError(f"{label}无效", code="DEVELOPMENT_MATERIAL_INVALID_ID") from exc
    if result <= 0:
        raise DomainError(f"{label}无效", code="DEVELOPMENT_MATERIAL_INVALID_ID")
    return result


def product_scope(data):
    source = data.get("productSource", "archive")
    if source not in {"archive", "custom"}:
        raise DomainError("产品来源无效", code="DEVELOPMENT_MATERIAL_PRODUCT_SOURCE_INVALID")
    other = "customProductId" if source == "archive" else "productArchiveId"
    if data.get(other) not in (None, ""):
        raise DomainError("产品来源与产品编号不匹配", code="DEVELOPMENT_MATERIAL_PRODUCT_MISMATCH")
    key = "productArchiveId" if source == "archive" else "customProductId"
    identity = positive_id(data.get(key), "产品编号")
    return source, identity


def workspace_scope(workspace):
    source, identity = workspace.product_key.split(":", 1)
    return source, int(identity)


def validate_workspace_context(workspace, data, *, require_collection=False):
    check_material_area(workspace.material_area, data)
    if workspace.deleted_at is not None:
        raise DomainError("资料夹已删除", code="MATERIAL_COLLECTION_NOT_FOUND", status_code=404)
    if require_collection or "collectionId" in data:
        supplied = data.get("collectionId")
        expected = collection_id_for(workspace)
        supplied = positive_id(supplied, "资料夹编号") if supplied not in (None, "") else None
        if supplied != expected and not (supplied is None and workspace.kind == "development"):
            raise DomainError("条目不属于当前资料区", code="DEVELOPMENT_MATERIAL_WORKSPACE_MISMATCH", status_code=404)
    if any(key in data for key in ("productSource", "productArchiveId", "customProductId")):
        if product_scope(data) != workspace_scope(workspace):
            raise DomainError("条目不属于当前产品", code="DEVELOPMENT_MATERIAL_PRODUCT_MISMATCH", status_code=404)


def link_scope(link):
    return workspace_scope(link.workspace)


def folder_scope(folder):
    return folder.product_source, folder.product_archive_id if folder.product_source == "archive" else folder.custom_product_id


def scope_filter(scope, workspace):
    source, identity = scope
    return {"workspace": workspace, "product_source": source, "product_archive_id" if source == "archive" else "custom_product_id": identity}


def validate_product(scope, *, write=False):
    source, identity = scope
    if source == "archive":
        product_archive_client.validated_product_snapshot(identity, allow_inactive=not write)
    elif write:
        custom_product_snapshot(identity)  # Locks the source tree before the material workspace.
    else:
        node = CustomProductNode.all_objects.filter(pk=identity, kind=CustomProductNode.KIND_PRODUCT).first()
        if node is None:
            raise DomainError("自定义产品不存在", code="CUSTOM_PRODUCT_NOT_FOUND", status_code=404)


def workspace_key(scope):
    return f"{scope[0]}:{scope[1]}"


def check_workspace_revision(workspace, expected, *, required=True):
    if required or expected is not None:
        if isinstance(expected, bool) or not str(expected).isdecimal():
            raise DomainError("请提供当前资料修订号", code="DEVELOPMENT_MATERIAL_REVISION_REQUIRED")
        if int(expected) != workspace.revision:
            raise DomainError("资料已被其他人修改，请刷新并核对后重试", code="DEVELOPMENT_MATERIAL_REVISION_CONFLICT", status_code=409)


def collection_id_for(workspace):
    return workspace.pk


def lock_catalog(scope, *, expose_legacy=True):
    """Permanent product mutex and compatibility alias, including after soft deletion."""
    key = workspace_key(scope)
    DevelopmentMaterialWorkspace.objects.get_or_create(product_key=key, kind="development", defaults={"material_area": "development", "name": "原开发资料" if expose_legacy else ""})
    return DevelopmentMaterialWorkspace.objects.select_for_update().get(product_key=key, kind="development")


def lock_workspace(scope, *, collection_id=None, expected=None, require_revision=False, area=None):
    key = workspace_key(scope)
    if collection_id not in (None, ""):
        workspace = DevelopmentMaterialWorkspace.objects.select_for_update().filter(
            pk=positive_id(collection_id, "资料夹编号"), product_key=key, deleted_at__isnull=True,
        ).first()
        if workspace is None:
            raise DomainError("资料夹不存在或不属于当前产品", code="MATERIAL_COLLECTION_NOT_FOUND", status_code=404)
    else:
        workspace = lock_catalog(scope)
        if not workspace.name and workspace.deleted_at is None:
            workspace.name = "原开发资料"
            workspace.save(update_fields=["name"])
    validate_workspace_context(workspace, {"materialArea": area} if area is not None else {})
    check_workspace_revision(workspace, expected, required=require_revision)
    return workspace


def bump(workspace):
    workspace.revision += 1
    workspace.save(update_fields=["revision", "updated_at"])
    return workspace.revision


def get_folder(identity):
    folder = Folder.objects.select_related("workspace").filter(pk=positive_id(identity, "目录编号"), deleted_at__isnull=True, workspace__deleted_at__isnull=True).first()
    if folder is None:
        raise DomainError("开发资料目录不存在或已删除", code="DEVELOPMENT_MATERIAL_FOLDER_NOT_FOUND", status_code=404)
    return folder


def lock_folder(request, identity, *, collection_id=None, expected=None, require_revision=False, area=None):
    require_access(request, write=True)
    original = get_folder(identity)
    scope = folder_scope(original)
    validate_product(scope, write=True)
    workspace = lock_workspace(scope, collection_id=collection_id, expected=expected, require_revision=require_revision, area=area)
    require_access(request, write=True, workspace=workspace)
    if original.workspace_id != workspace.pk:
        raise DomainError("目录不属于当前资料区", code="DEVELOPMENT_MATERIAL_WORKSPACE_MISMATCH", status_code=404)
    folder = get_folder(identity)
    return folder, workspace


def folder_snapshot(folder):
    return {
        "id": folder.pk, "materialArea": folder.workspace.material_area, "collectionId": collection_id_for(folder.workspace),
        "workspaceName": folder.workspace.name or "开发资料", "productSource": folder.product_source,
        "productArchiveId": folder.product_archive_id, "customProductId": folder.custom_product_id,
        "parentFolderId": folder.parent_folder_id, "name": folder.name,
        "sortOrder": folder.sort_order, "revision": folder.revision,
        "createdBy": folder.created_by_user_id, "updatedBy": folder.updated_by_user_id,
        "createdAt": folder.created_at, "updatedAt": folder.updated_at,
    }


def attachment_payload(attachment):
    return {
        "id": attachment.pk, "originalName": attachment.original_name,
        "contentType": attachment.content_type, "size": attachment.size_bytes,
        "uploadedAt": attachment.uploaded_at, "uploadedBy": attachment.uploaded_by_user_id,
        "uploadedByName": attachment.uploaded_by_name_snapshot,
        "downloadUrl": f"/api/dev-management/attachments/{attachment.pk}/download",
        "previewUrl": f"/api/dev-management/attachments/{attachment.pk}/preview",
    }


@transaction.atomic
def list_materials(request, params):
    require_access(request)
    scope = product_scope(params)
    validate_product(scope)
    # Also serialize an empty product against its first concurrent write.
    workspace = lock_workspace(scope, collection_id=params.get("collectionId"), area=parse_material_area(params))
    require_access(request, workspace=workspace)
    rows = list(Folder.objects.filter(**scope_filter(scope, workspace), deleted_at__isnull=True))
    by_id = {row.pk: {**folder_snapshot(row), "files": [], "childCount": 0} for row in rows}
    for row in rows:
        if row.parent_folder_id in by_id:
            by_id[row.parent_folder_id]["childCount"] += 1
    from ..access.permission_service import scope_attachment_queryset
    links = list(DevelopmentMaterialAttachment.objects.filter(workspace=workspace, attachment__deleted_at__isnull=True).filter(models.Q(folder__isnull=True) | models.Q(folder_id__in=by_id)).select_related("attachment").order_by("sort_order", "id"))
    visible_ids = set(scope_attachment_queryset(raw_request(request), Attachment.objects.filter(pk__in=[link.attachment_id for link in links])).values_list("pk", flat=True)) if links else set()
    for row in by_id.values():
        row["fileCount"] = 0
    for link in links:
        if link.folder_id is None:
            continue
        by_id[link.folder_id]["fileCount"] += 1
        if link.attachment_id in visible_ids:
            by_id[link.folder_id]["files"].append(file_payload(link))
    for row in by_id.values():
        row["restrictedFileCount"] = row["fileCount"] - len(row["files"])
    return {
        "materialArea": workspace.material_area, "collectionId": workspace.pk,
        "fileManagerVersion": 1, "rootFiles": [file_payload(link) for link in links if link.folder_id is None and link.attachment_id in visible_ids],
        "restrictedRootFileCount": sum(1 for link in links if link.folder_id is None and link.attachment_id not in visible_ids),
        "ok": True, "productSource": scope[0], "productArchiveId": scope[1] if scope[0] == "archive" else None,
        "customProductId": scope[1] if scope[0] == "custom" else None,
        "revision": workspace.revision if workspace else 0,
        "definitionId": workspace.definition_id,
        "folders": list(by_id.values()), "capabilities": {"read": True, "write": allowed(request, write=True, workspace=workspace)},
    }


def file_payload(link):
    from urllib.parse import urlencode
    source, identity = workspace_scope(link.workspace)
    context = {"materialArea": link.workspace.material_area, "productSource": source, "productArchiveId" if source == "archive" else "customProductId": identity}
    if collection_id_for(link.workspace):
        context["collectionId"] = link.workspace_id
    return {**attachment_payload(link.attachment), "fileId": link.pk, "attachmentId": link.attachment_id,
            "materialArea": link.workspace.material_area, "collectionId": collection_id_for(link.workspace), "workspaceName": link.workspace.name or "开发资料",
            "originalName": link.name, "name": link.name, "parentFolderId": link.folder_id,
            "updatedAt": link.updated_at, "updatedBy": link.updated_by_user_id,
            "downloadUrl": f"/api/dev-management/development-materials/files/{link.pk}/download?{urlencode(context)}"}


def clean_name(value):
    if not isinstance(value, str):
        raise DomainError("目录名称必须是文字", code="DEVELOPMENT_MATERIAL_FOLDER_NAME_INVALID")
    name = value.strip()
    if not name or len(name) > 255:
        raise DomainError("名称必填，最多255个字符", code="DEVELOPMENT_MATERIAL_FOLDER_NAME_INVALID")
    if name in {".", ".."} or any(ord(c) < 32 or c in '/\\:*?"<>|' for c in name) or name.endswith("."):
        raise DomainError("名称不能包含路径分隔符、特殊字符或以句点结尾", code="DEVELOPMENT_MATERIAL_FOLDER_NAME_INVALID")
    return name


def parent_for(scope, identity, workspace):
    if identity is None:
        return None
    parent = get_folder(identity)
    if folder_scope(parent) != scope or parent.workspace_id != workspace.pk:
        raise DomainError("只能操作同一资料区内的目录", code="DEVELOPMENT_MATERIAL_PRODUCT_MISMATCH")
    return parent


def check_duplicate(scope, parent, name, workspace, *, exclude=None):
    if Folder.objects.filter(**scope_filter(scope, workspace), parent_folder=parent, name=name, deleted_at__isnull=True).exclude(pk=exclude).exists():
        raise DomainError("同级目录名称已存在", code="DEVELOPMENT_MATERIAL_FOLDER_NAME_EXISTS", status_code=409)


def ordered_siblings(scope, parent, workspace, *, exclude=None):
    return list(Folder.objects.filter(**scope_filter(scope, workspace), parent_folder=parent, deleted_at__isnull=True).exclude(pk=exclude).order_by("sort_order", "id"))


def order_value(data, default, maximum):
    value = data.get("sortOrder", default)
    if isinstance(value, bool) or not str(value).isdecimal():
        raise DomainError("排序必须为非负整数", code="DEVELOPMENT_MATERIAL_SORT_INVALID")
    return min(int(value), maximum)


def reorder(siblings, folder, index, revision, request):
    siblings.insert(index, folder)
    for position, row in enumerate(siblings):
        if row.sort_order != position or row.pk == folder.pk:
            row.sort_order = position
            row.revision = revision
            row.updated_by_user_id = actor_id(request)
            row.save(update_fields=["sort_order", "revision", "updated_at", "updated_by_user_id"])


@transaction.atomic
def create_folder(request, data):
    require_access(request, write=True)
    scope = product_scope(data)
    validate_product(scope, write=True)
    workspace = lock_workspace(scope, collection_id=data.get("collectionId"), expected=data.get("expectedRevision"), require_revision=True, area=parse_material_area(data))
    require_access(request, write=True, workspace=workspace)
    parent = parent_for(scope, data.get("parentFolderId"), workspace)
    name = clean_name(data.get("name"))
    check_duplicate(scope, parent, name, workspace)
    siblings = ordered_siblings(scope, parent, workspace)
    index = order_value(data, len(siblings), len(siblings))
    revision = bump(workspace)
    folder = Folder.objects.create(**scope_filter(scope, workspace), parent_folder=parent, name=name, sort_order=index, revision=revision, created_by_user_id=actor_id(request), updated_by_user_id=actor_id(request))
    reorder(siblings, folder, index, revision, request)
    record_audit_change(request, object_type="development_material_folder", object_id=folder.pk, action="create", summary=name, after=folder_snapshot(folder))
    return {**folder_snapshot(folder), "workspaceRevision": revision, "files": [], "fileCount": 0, "childCount": 0}


@transaction.atomic
def update_folder(request, identity, data):
    folder, workspace = lock_folder(request, identity, collection_id=data.get("collectionId"), expected=data.get("expectedRevision"), require_revision=True, area=parse_material_area(data))
    if any(key in data for key in ("productSource", "productArchiveId", "customProductId")):
        raise DomainError("目录不能更换所属产品", code="DEVELOPMENT_MATERIAL_PRODUCT_MISMATCH")
    scope = folder_scope(folder)
    before = folder_snapshot(folder)
    parent = parent_for(scope, data["parentFolderId"], workspace) if "parentFolderId" in data else folder.parent_folder
    current = parent
    seen = set()
    while current:
        if current.pk == folder.pk or current.pk in seen:
            raise DomainError("目录不能移动到自身或子目录", code="DEVELOPMENT_MATERIAL_FOLDER_CYCLE")
        seen.add(current.pk)
        current = current.parent_folder
    name = clean_name(data.get("name", folder.name))
    check_duplicate(scope, parent, name, workspace, exclude=folder.pk)
    siblings = ordered_siblings(scope, parent, workspace, exclude=folder.pk)
    index = order_value(data, folder.sort_order if folder.parent_folder_id == (parent.pk if parent else None) else len(siblings), len(siblings))
    revision = bump(workspace)
    folder.name, folder.parent_folder = name, parent
    folder.revision, folder.updated_by_user_id = revision, actor_id(request)
    folder.save(update_fields=["name", "parent_folder", "revision", "updated_by_user_id", "updated_at"])
    reorder(siblings, folder, index, revision, request)
    record_audit_change(request, object_type="development_material_folder", object_id=folder.pk, action="update", summary=name, before=before, after=folder_snapshot(folder))
    return {**folder_snapshot(folder), "workspaceRevision": revision}


@transaction.atomic
def delete_folder(request, identity, data):
    folder, workspace = lock_folder(request, identity, collection_id=data.get("collectionId"), expected=data.get("expectedRevision"), require_revision=True, area=parse_material_area(data))
    rows = list(Folder.objects.filter(**scope_filter(folder_scope(folder), workspace), deleted_at__isnull=True))
    children = defaultdict(list)
    for row in rows:
        children[row.parent_folder_id].append(row.pk)
    ids, pending = set(), [folder.pk]
    while pending:
        current = pending.pop()
        if current in ids:
            continue
        ids.add(current)
        pending.extend(children[current])
    links = DevelopmentMaterialAttachment.objects.filter(folder_id__in=ids)
    from .file_manager import ensure_visible
    ensure_visible(request, list(links.select_related("attachment")))
    snapshot = {"folders": [folder_snapshot(row) for row in rows if row.pk in ids], "files": [{"folderId": link.folder_id, **attachment_payload(link.attachment)} for link in links.select_related("attachment")]}
    if (len(ids) > 1 or snapshot["files"]) and data.get("confirmRecursive") is not True:
        raise DomainError("目录包含子目录或文件，请确认递归删除", code="DEVELOPMENT_MATERIAL_RECURSIVE_CONFIRM_REQUIRED", status_code=409)
    _, orphan_ids = AttachmentService.remove_links(links)
    AttachmentService.clean_material_orphans(orphan_ids)
    revision = bump(workspace)
    Folder.objects.filter(pk__in=ids).update(deleted_at=timezone.now(), revision=revision, updated_by_user_id=actor_id(request), updated_at=timezone.now())
    record_audit_change(request, object_type="development_material_folder", object_id=folder.pk, action="delete", summary=folder.name, before=snapshot)
    return {"ok": True, "deleted": True, "revision": revision, "deletedFolderCount": len(ids), "deletedFileCount": len(snapshot["files"])}
