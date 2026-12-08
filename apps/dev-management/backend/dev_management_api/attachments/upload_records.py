"""Product-scoped successful upload history; never a client-written activity log."""
from django.db.models import Q, CharField
from django.db.models.functions import Coalesce

from .models import Attachment, DevelopmentMaterialWorkspace, MaterialUploadRecord
from ..shared.authentication import raw_request
from ..shared.services import actor_context, actor_id, actor_name


def record_upload(request, attachment, *, workspace=None, file_link=None, version=None, operation_key=None):
    from ..development_materials.services import workspace_scope
    from ..versions.main_access import branch_kind
    branch = version.branch if version else None
    if workspace:
        source, product = workspace_scope(workspace)
        parts, seen, folder = [], set(), file_link.folder if file_link else None
        while folder and folder.pk not in seen:
            seen.add(folder.pk)
            parts.insert(0, folder.name)
            folder = folder.parent_folder
        target = workspace.name or "开发资料"
        definition = workspace.definition_id or ""
        path = " / ".join([target, *parts, file_link.name])
        area = workspace.material_area
    elif version:
        source = branch.product_source
        product = branch.product_archive_id if source == "archive" else branch.custom_product_id
        if not product:
            return None  # Historical unspecific version lines have no product workspace.
        target, area = branch.name, branch.material_area
        definition = branch_kind(request, branch) or ""
        path = " / ".join([target, version.version_label, attachment.original_name])
    else:
        return None
    actor = actor_context(request)
    record, _ = MaterialUploadRecord.objects.get_or_create(
        operation_key=operation_key or f"attachment:{attachment.pk}",
        defaults={
            "product_source": source, "product_id": product, "material_area": area,
            "workspace": workspace, "branch": branch, "version": version, "file_link": file_link,
            "attachment": attachment, "definition_id_snapshot": definition,
            "target_name": target, "target_path": path,
            "file_name": file_link.name if file_link else attachment.original_name,
            "content_type": attachment.content_type, "size_bytes": attachment.size_bytes,
            "uploaded_by_user_id": actor_id(request), "uploaded_by_name_snapshot": actor_name(request),
            "actor_user_id": actor["actor_user_id"], "actor_name_snapshot": actor["actor_name"],
            "uploaded_at": attachment.uploaded_at,
        },
    )
    attachment.upload_record_id = record.pk
    return record


def visible_records(request, params):
    from ..development_materials.services import product_scope, allowed, validate_product, require_access
    from ..versions.models import VersionBranch
    from ..versions.main_access import main_access, attachment_kinds
    from ..access.permission_service import scope_version_branch_queryset, scope_attachment_queryset
    from ..shared.material_areas import material_area
    source, product = product_scope(params)
    require_access(request)
    validate_product((source, product))
    area = material_area(params)
    workspaces = DevelopmentMaterialWorkspace.objects.filter(product_key=f"{source}:{product}")
    workspace_ids = [row.pk for row in workspaces if allowed(request, workspace=row)]
    branches = VersionBranch.objects.filter(product_source=source, **{
        "product_archive_id" if source == "archive" else "custom_product_id": product,
    })
    branch_ids = scope_version_branch_queryset(raw_request(request), branches).values("pk")
    # Null references are retained historical records. Protected ACL remains independent
    # even after deletion; independent removed roots have no readable entry point.
    definitions = [key for key, value in main_access(request).items() if value["read"]]
    roots = Q(workspace_id__in=workspace_ids) | Q(branch_id__in=branch_ids)
    roots |= Q(workspace__isnull=True, branch__isnull=True, definition_id_snapshot__in=definitions)
    rows = MaterialUploadRecord.objects.filter(product_source=source, product_id=product).filter(roots)
    rows = rows.annotate(current_area=Coalesce("workspace__material_area", "branch__material_area", "material_area", output_field=CharField()))
    if area:
        rows = rows.filter(current_area=area)
    # An accessible original destination cannot bypass a different current/shared ACL.
    attachments = Attachment.objects.filter(deleted_at__isnull=True)
    permitted = scope_attachment_queryset(raw_request(request), attachments).values("pk")
    access = main_access(request)
    blocked = [identity for identity, keys in attachment_kinds(request).items()
               if any(not access.get(key, {}).get("read", False) for key in keys)]
    return rows.filter(Q(attachment__isnull=True) | Q(attachment__deleted_at__isnull=False) | Q(attachment_id__in=permitted)).exclude(attachment_id__in=blocked).select_related(
        "attachment", "workspace", "branch", "version", "file_link__folder",
    )


def record_payload(row):
    attachment = row.attachment
    available = bool(attachment and not attachment.deleted_at)
    if row.workspace_id:
        available = available and bool(row.file_link_id and not row.workspace.deleted_at)
        if available and row.file_link.folder_id:
            available = not row.file_link.folder.deleted_at
    else:
        available = available and bool(row.version_id and not row.version.deleted_at and row.branch_id and not row.branch.deleted_at)
        if available:
            available = row.version.attachment_links.filter(attachment_id=attachment.pk, retention_deleted_at__isnull=True).exists()
    result = {
        "id": row.pk, "uploadRecordId": row.pk, "productSource": row.product_source,
        "productArchiveId" if row.product_source == "archive" else "customProductId": row.product_id,
        "materialArea": row.current_area, "collectionId": row.workspace_id, "branchId": row.branch_id,
        "fileId": row.file_link_id, "attachmentId": row.attachment_id,
        "fileName": row.file_name, "targetName": row.target_name, "targetPath": row.target_path,
        "contentType": row.content_type, "size": row.size_bytes,
        "uploadedBy": row.uploaded_by_user_id, "uploadedByName": row.uploaded_by_name_snapshot,
        "uploadedAt": row.uploaded_at, "available": available,
        "operationId": row.operation_key.rsplit(":", 1)[-1] if row.operation_key.startswith(("workspace:", "version:")) else None,
        "status": "succeeded", "contentStatus": "available" if available else "removed",
    }
    # Actor information remains in the server audit; normal readers see the effective uploader.
    if available:
        result.update(previewUrl=f"/api/dev-management/attachments/{attachment.pk}/preview",
                      downloadUrl=f"/api/dev-management/attachments/{attachment.pk}/download")
    return result
