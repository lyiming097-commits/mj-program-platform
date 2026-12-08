from __future__ import annotations

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .models import (
    Attachment,
    RequirementAttachment,
    SoftwareDefectAttachment,
    StageOutputAttachment,
    TaskAttachment,
    VersionAttachment,
    DevelopmentMaterialAttachment,
)
from ..projects.models import ProjectStageOutput
from ..projects.locking import lock_attachment_projects
from ..requirements.models import DevelopmentRequirement
from ..software_defects.models import SoftwareDefect
from ..tasks.models import ProjectTask
from ..versions.models import VersionLog
from ..shared.audit import record_audit_change
from ..shared.audit_snapshots import attachment_snapshot
from ..shared.exceptions import DomainError
from ..shared.services import actor_id, actor_name, public_no
from .storage import StorageAdapter
from ..catalogs import product_archive_client
from ..versions.models import VersionBranch
from ..versions.verification import VersionVerificationService
from .retention import VersionAttachmentRetentionService
from ..versions.main_access import require_branch_write, invalidate_attachment_access, branch_kind


class AttachmentService:
    @staticmethod
    def lock_materials(request, *, attachment=None, entity_type=None, entity_id=None):
        from ..development_materials.services import folder_scope, get_folder, lock_workspace, require_access, validate_product, link_scope, collection_id_for, workspace_scope
        folders = list(attachment.development_material_links.select_related("folder").all()) if attachment else []
        targets = [link.folder for link in folders if link.folder_id]
        if entity_type == "developmentMaterialFolder":
            from ..development_materials.services import validate_workspace_context
            target = get_folder(entity_id)
            validate_workspace_context(target.workspace, request.data, require_collection=True)
            targets.append(target)
        scopes = sorted({folder_scope(folder) for folder in targets} | {link_scope(link) for link in folders})
        if scopes:
            require_access(request, write=True)
            from ..catalogs.custom_product_service import lock_custom_catalog_nodes
            custom_ids = {identity for source, identity in scopes if source == "custom"}
            if attachment:
                custom_ids.update(VersionLog.objects.filter(attachment_links__attachment=attachment, branch__product_source="custom").values_list("branch__custom_product_id", flat=True))
            if entity_type == "version":
                custom_ids.update(VersionLog.objects.filter(pk=entity_id, branch__product_source="custom").values_list("branch__custom_product_id", flat=True))
            lock_custom_catalog_nodes(custom_ids)
        for scope in scopes:
            validate_product(scope, write=True)
        areas = {link.workspace_id: link.workspace for link in folders}
        areas.update({folder.workspace_id: folder.workspace for folder in targets})
        workspaces = [lock_workspace(workspace_scope(area),
                                     collection_id=collection_id_for(area))
                      for area in sorted(areas.values(), key=lambda area: (area.product_key, area.pk))]
        for workspace in workspaces:
            require_access(request, write=True, workspace=workspace)
        for folder in targets:
            get_folder(folder.pk)  # Recheck after waiting for deletion or upload.
        return workspaces

    @staticmethod
    def check_material_locks(attachment, workspaces):
        # A new folder link may have appeared while waiting for the attachment.
        # Retry instead of locking another product out of the global lock order.
        held = {workspace.pk for workspace in workspaces}
        if any(link.workspace_id not in held
               for link in attachment.development_material_links.select_related("folder").all()):
            raise DomainError("附件关联已变化，请刷新后重试", code="DEVELOPMENT_MATERIAL_LINK_CONFLICT", status_code=409)

    @staticmethod
    def clean_material_orphans(attachment_ids):
        """Delete bytes only after the relation transaction commits successfully."""
        keys = list(Attachment.objects.filter(pk__in=attachment_ids, deleted_at__isnull=False).values_list("storage_key", flat=True))
        for key in keys:
            transaction.on_commit(lambda key=key: StorageAdapter.delete(key))

    @staticmethod
    def _ensure_project_mutable(project):
        if project.deleted_at is not None:
            raise DomainError("项目不存在或已删除", code="PROJECT_NOT_FOUND", status_code=404)

    @classmethod
    def _ensure_attachment_mutable(cls, attachment, request):
        if attachment.weekly_report_links.exists():
            raise DomainError("请在周报中修改附件，避免绕过周报修订校验", code="WEEKLY_REPORT_ATTACHMENT_IMMUTABLE", status_code=409)
        versions = list(
            VersionLog.objects.select_for_update(of=("self",)).select_related("branch").filter(
                attachment_links__attachment=attachment,
            ).order_by("pk")
        )
        for version in versions:
            if version.deleted_at is not None and not branch_kind(request, version.branch):
                continue
            require_branch_write(request, version.branch)
            if version.deleted_at is None:
                cls._ensure_version_mutable(version)
        return versions

    @staticmethod
    def _ensure_version_mutable(version):
        if version.branch.branch_type == VersionBranch.TYPE_FROZEN:
            raise DomainError("不迭代分支不能维护版本", code="VERSION_BRANCH_FROZEN", status_code=409)
        if version.branch.status != VersionBranch.STATUS_ACTIVE:
            raise DomainError(
                "版本线已停用，只能查看历史记录",
                code="VERSION_BRANCH_INACTIVE",
                status_code=409,
            )
        if version.branch.product_source == VersionBranch.PRODUCT_SOURCE_CUSTOM:
            from ..catalogs.custom_product_service import custom_product_snapshot

            custom_product_snapshot(version.branch.custom_product_id)
        else:
            product_archive_client.validated_product_snapshot(version.branch.product_archive_id)

    @staticmethod
    def open_file(attachment):
        return StorageAdapter.open(attachment.storage_key)

    @staticmethod
    def _has_links(attachment) -> bool:
        from ..projects.models import ProjectWeeklyReportUpload
        return (
            attachment.requirement_links.exists()
            or attachment.software_defect_links.exists()
            or attachment.task_links.exists()
            or attachment.stage_output_links.exists()
            or attachment.version_links.exists()
            or attachment.development_material_links.exists()
            or attachment.weekly_report_links.exists()
            or ProjectWeeklyReportUpload.objects.filter(attachment=attachment).exists()
        )

    @classmethod
    def lock_for_link_changes(cls, attachment_ids, *, request=None, locked_roots=None) -> dict[int, Attachment]:
        normalized_ids = sorted({int(attachment_id) for attachment_id in attachment_ids if attachment_id})
        if not normalized_ids:
            return {}
        from ..versions.branch_lifecycle import lock_branch_roots, _root_id
        related_branches = set(VersionLog.objects.filter(
            attachment_links__attachment_id__in=normalized_ids,
        ).values_list("branch_id", flat=True))
        if locked_roots is None:
            locked_roots = lock_branch_roots(related_branches, include_deleted=True)
        attachments = {
            attachment.pk: attachment
            for attachment in Attachment.objects.select_for_update()
            .filter(pk__in=normalized_ids)
            .order_by("pk")
        }
        # A concurrent link may have joined another tree while we waited. Do not
        # acquire that root out of order while already holding the file lock.
        current_branches = VersionLog.objects.filter(
            attachment_links__attachment_id__in=attachments,
        ).values_list("branch_id", flat=True).distinct()
        if any(_root_id(identity, include_deleted=True) not in locked_roots for identity in current_branches):
            raise DomainError("附件关联已变化，请刷新后重试", code="VERSION_ATTACHMENT_LINK_CONFLICT", status_code=409)
        if request is not None:
            from ..shared.authentication import raw_request
            raw_request(request).__dict__.pop("_version_branch_kinds", None)
            invalidate_attachment_access(request)
            for branch in VersionBranch.objects.filter(logs__attachment_links__attachment_id__in=attachments).distinct().order_by("pk"):
                if branch_kind(request, branch):
                    require_branch_write(request, branch)
        return attachments

    @classmethod
    @transaction.atomic
    def remove_links(cls, links) -> tuple[set[int], set[int]]:
        attachment_ids = {
            attachment_id
            for attachment_id in links.values_list("attachment_id", flat=True).distinct()
            if attachment_id is not None
        }
        if not attachment_ids:
            return set(), set()

        attachments = cls.lock_for_link_changes(attachment_ids)
        links.delete()

        soft_deleted_ids = {
            attachment_id
            for attachment_id, attachment in attachments.items()
            if attachment.deleted_at is None and not cls._has_links(attachment)
        }
        if soft_deleted_ids:
            deleted_at = timezone.now()
            Attachment.objects.filter(
                pk__in=soft_deleted_ids,
                deleted_at__isnull=True,
            ).update(deleted_at=deleted_at)
            for attachment_id in soft_deleted_ids:
                attachments[attachment_id].deleted_at = deleted_at

        return attachment_ids, soft_deleted_ids

    @classmethod
    def _lock_active_attachment(cls, attachment, *, version_id=None) -> Attachment:
        from ..versions.branch_lifecycle import lock_branch_roots
        branches = set(VersionLog.objects.filter(attachment_links__attachment_id=attachment.pk).values_list("branch_id", flat=True))
        if version_id is not None:
            branches.update(VersionLog.objects.filter(pk=version_id).values_list("branch_id", flat=True))
        roots = lock_branch_roots(branches, include_deleted=True)
        locked = cls.lock_for_link_changes([attachment.pk], locked_roots=roots).get(attachment.pk)
        if locked is None or not cls.queryset().filter(pk=attachment.pk).exists():
            raise DomainError(
                "附件不存在或已删除",
                code="ATTACHMENT_NOT_FOUND",
                status_code=404,
            )
        return locked

    @staticmethod
    def queryset(filters=None):
        filters = filters or {}
        queryset = Attachment.objects.filter(deleted_at__isnull=True)
        entity_type = filters.get("entityType")
        entity_id = filters.get("entityId")
        if entity_type and entity_id:
            if entity_type == "projectWeeklyReportDraft":
                queryset = queryset.filter(weekly_report_upload__project_id=entity_id)
            elif entity_type == "projectWeeklyReport":
                queryset = queryset.filter(weekly_report_links__report_id=entity_id)
            elif entity_type == "requirement":
                queryset = queryset.filter(requirement_links__requirement_id=entity_id)
            elif entity_type == "softwareDefect":
                queryset = queryset.filter(software_defect_links__software_defect_id=entity_id)
            elif entity_type == "task":
                queryset = queryset.filter(task_links__task_id=entity_id)
            elif entity_type == "stageOutput":
                queryset = queryset.filter(stage_output_links__stage_output_id=entity_id)
            elif entity_type == "version":
                queryset = queryset.filter(
                    version_links__version_log_id=entity_id,
                    version_links__retention_deleted_at__isnull=True,
                    version_links__version_log__deleted_at__isnull=True,
                    version_links__version_log__branch__deleted_at__isnull=True,
                )
            elif entity_type == "developmentMaterialFolder":
                queryset = queryset.filter(
                    development_material_links__folder_id=entity_id,
                    development_material_links__folder__deleted_at__isnull=True,
                )
        queryset = queryset.filter(
            Q(requirement_links__isnull=False)
            | Q(software_defect_links__isnull=False)
            | Q(task_links__isnull=False)
            | Q(stage_output_links__isnull=False)
            | Q(weekly_report_links__report__submitted_at__isnull=False, weekly_report_links__report__project__deleted_at__isnull=True)
            | Q(weekly_report_upload__isnull=False)
            | Q(version_links__retention_deleted_at__isnull=True,
                version_links__version_log__deleted_at__isnull=True,
                version_links__version_log__branch__deleted_at__isnull=True)
            | Q(development_material_links__isnull=False, development_material_links__folder__deleted_at__isnull=True)
            | Q(
                requirement_links__isnull=True,
                software_defect_links__isnull=True,
                task_links__isnull=True,
                stage_output_links__isnull=True,
                version_links__isnull=True,
                development_material_links__isnull=True,
            )
        )
        return queryset.distinct().order_by("-uploaded_at", "-id")

    @classmethod
    @transaction.atomic
    def link(cls, attachment, *, entity_type: str, entity_id: int, request=None, audit_link=True):
        material_workspaces = cls.lock_materials(request, attachment=attachment, entity_type=entity_type, entity_id=entity_id)
        lock_attachment_projects(entity_type=entity_type, entity_id=entity_id)
        # Serialize attachment submissions with cross-category reassignment.
        if entity_type in {"requirement", "softwareDefect"}:
            model = DevelopmentRequirement if entity_type == "requirement" else SoftwareDefect
            if not model.objects.select_for_update().filter(pk=entity_id, deleted_at__isnull=True).first():
                if not model.all_objects.filter(pk=entity_id).exists():
                    raise DomainError("需求不存在", code="REQUIREMENT_NOT_FOUND", status_code=404)
                raise DomainError("需求已转换或删除，请刷新后重试", code="REQUIREMENT_NO_LONGER_ACTIVE", status_code=409)
        attachment = cls._lock_active_attachment(attachment, version_id=entity_id if entity_type == "version" else None)
        cls.check_material_locks(attachment, material_workspaces)
        cls._ensure_attachment_mutable(attachment, request)
        before = attachment_snapshot(attachment)
        if entity_type == "projectWeeklyReportDraft":
            from ..projects.weekly_reports import stage_upload
            return stage_upload(attachment, entity_id, request)
        if entity_type == "requirement":
            parent = DevelopmentRequirement.objects.filter(pk=entity_id, deleted_at__isnull=True).first()
            if parent is None:
                raise DomainError("硬件需求不存在", code="REQUIREMENT_NOT_FOUND", status_code=404)
            link = RequirementAttachment.objects.get_or_create(requirement=parent, attachment=attachment)[0]
        elif entity_type == "softwareDefect":
            parent = SoftwareDefect.objects.filter(pk=entity_id, deleted_at__isnull=True).first()
            if parent is None:
                raise DomainError("软件需求不存在", code="SOFTWARE_DEFECT_NOT_FOUND", status_code=404)
            link = SoftwareDefectAttachment.objects.get_or_create(
                software_defect=parent, attachment=attachment,
            )[0]
        elif entity_type == "task":
            parent = ProjectTask.objects.filter(pk=entity_id, deleted_at__isnull=True).first()
            if parent is None:
                raise DomainError("任务不存在", code="TASK_NOT_FOUND", status_code=404)
            cls._ensure_project_mutable(parent.project)
            link = TaskAttachment.objects.get_or_create(task=parent, attachment=attachment)[0]
        elif entity_type == "stageOutput":
            parent = ProjectStageOutput.objects.filter(
                pk=entity_id,
                project_stage__project__deleted_at__isnull=True,
            ).first()
            if parent is None:
                raise DomainError("项目成果不存在", code="STAGE_OUTPUT_NOT_FOUND", status_code=404)
            cls._ensure_project_mutable(parent.project_stage.project)
            link = StageOutputAttachment.objects.get_or_create(stage_output=parent, attachment=attachment)[0]
        elif entity_type == "version":
            parent = VersionVerificationService.lock(entity_id)
            require_branch_write(request, parent.branch)
            cls._ensure_version_mutable(parent)
            VersionAttachmentRetentionService.ensure_upload_allowed(parent)
            link, created = VersionAttachment.objects.get_or_create(version_log=parent, attachment=attachment)
            if created:
                VersionVerificationService.reset_locked(parent, request=request)
            VersionAttachmentRetentionService.capture_attachment_metadata(link)
            VersionAttachmentRetentionService.reconcile()
        elif entity_type == "developmentMaterialFolder":
            from .models import DevelopmentMaterialFolder
            folder = DevelopmentMaterialFolder.objects.filter(pk=entity_id, deleted_at__isnull=True).first()
            if folder is None:
                raise DomainError("开发资料目录不存在", code="DEVELOPMENT_MATERIAL_FOLDER_NOT_FOUND", status_code=404)
            from ..development_materials.services import lock_workspace, folder_scope, collection_id_for
            from ..development_materials.file_manager import available_name
            workspace = lock_workspace(folder_scope(folder), collection_id=collection_id_for(folder.workspace))
            link = DevelopmentMaterialAttachment.objects.filter(folder=folder, attachment=attachment).first()
            if link is None:
                link = DevelopmentMaterialAttachment.objects.create(
                    folder=folder, workspace=workspace, attachment=attachment,
                    name=available_name(workspace, folder, attachment.original_name),
                    updated_by_user_id=actor_id(request),
                )
        else:
            raise DomainError("不支持的附件关联类型", code="ATTACHMENT_ENTITY_TYPE_INVALID")
        invalidate_attachment_access(request)
        from ..development_materials.services import bump
        for workspace in material_workspaces:
            bump(workspace)
        if request is not None and audit_link:
            record_audit_change(
                request,
                object_type="attachment",
                object_id=attachment.pk,
                action="link",
                summary=attachment.original_name,
                before=before,
                after=attachment_snapshot(attachment),
            )
        return link

    @classmethod
    @transaction.atomic
    def create(cls, *, data, request):
        uploaded_file = data.pop("file", None)
        operation_id = data.pop("operationId", None)
        entity_type = data.pop("entityType", None)
        entity_id = data.pop("entityId", None)
        if entity_type == "projectWeeklyReportDraft" and uploaded_file is None:
            raise DomainError("请选择要上传的文件", code="ATTACHMENT_FILE_REQUIRED")
        if entity_type == "projectWeeklyReportDraft":
            from ..projects.weekly_reports import validate_upload
            validate_upload(uploaded_file)
        cls.lock_materials(request, entity_type=entity_type, entity_id=entity_id)
        lock_attachment_projects(entity_type=entity_type, entity_id=entity_id)
        if entity_type == "version" and entity_id:
            parent = VersionVerificationService.lock(entity_id)
            require_branch_write(request, parent.branch)
            if operation_id:
                from .models import MaterialUploadRecord
                previous = MaterialUploadRecord.objects.filter(operation_key=f"version:{entity_id}:{actor_id(request)}:{operation_id}").select_related("attachment").first()
                if previous:
                    previous_file = previous.attachment
                    if not uploaded_file or not previous_file or previous_file.deleted_at or (
                        previous.file_name != uploaded_file.name or previous.size_bytes != uploaded_file.size
                        or previous_file.checksum != StorageAdapter.checksum(uploaded_file)
                    ):
                        raise DomainError("上传操作已完成或文件已变化，请刷新核对", code="MATERIAL_UPLOAD_OPERATION_CONFLICT", status_code=409)
                    previous_file.upload_record_id = previous.pk
                    return previous_file
        if entity_type == "developmentMaterialFolder" and uploaded_file is None:
            raise DomainError("请选择要上传的文件", code="ATTACHMENT_FILE_REQUIRED")
        data.setdefault("attachment_no", public_no("A"))
        data["uploaded_by_user_id"] = actor_id(request)
        data["uploaded_by_name_snapshot"] = actor_name(request)
        storage_key = ""
        if uploaded_file is not None:
            max_upload_bytes = int(settings.DEV_MANAGEMENT_ATTACHMENT_MAX_UPLOAD_BYTES)
            if int(uploaded_file.size or 0) > max_upload_bytes:
                raise DomainError(
                    "附件不能超过500MB",
                    code="ATTACHMENT_TOO_LARGE",
                    status_code=413,
                )
            storage_key, url = StorageAdapter.save(uploaded_file)
            data.update({
                "original_name": (uploaded_file.name or "unnamed")[:255],
                "storage_key": storage_key,
                "url": url,
                "content_type": uploaded_file.content_type or "application/octet-stream",
                "size_bytes": uploaded_file.size,
                "checksum": StorageAdapter.checksum(uploaded_file),
            })
        if not data.get("original_name") or not data.get("storage_key"):
            raise DomainError("附件文件或存储信息不能为空", code="ATTACHMENT_FILE_REQUIRED")
        try:
            attachment = Attachment.objects.create(**data)
            link = None
            if entity_type and entity_id:
                link = cls.link(attachment, entity_type=entity_type, entity_id=entity_id, request=request, audit_link=False)
            record_audit_change(
                request, object_type="attachment", object_id=attachment.pk, action="create",
                summary=attachment.original_name, after=attachment_snapshot(attachment),
            )
            if uploaded_file is not None and entity_type in {"version", "developmentMaterialFolder"}:
                from .upload_records import record_upload
                record_upload(request, attachment,
                    version=parent if entity_type == "version" else None,
                    workspace=link.workspace if entity_type == "developmentMaterialFolder" else None,
                    file_link=link if entity_type == "developmentMaterialFolder" else None,
                    operation_key=f"version:{entity_id}:{actor_id(request)}:{operation_id}" if entity_type == "version" and operation_id else None)
        except Exception:
            if storage_key:
                StorageAdapter.delete(storage_key)
            raise
        return attachment

    @classmethod
    @transaction.atomic
    def update(cls, *, attachment, data, request):
        material_workspaces = cls.lock_materials(request, attachment=attachment)
        attachment = cls._lock_active_attachment(attachment)
        cls.check_material_locks(attachment, material_workspaces)
        if material_workspaces and set(data) - {"category", "metadata"}:
            raise DomainError("开发资料文件不支持更换文件、存储路径或重命名，请删除关联后重新上传", code="DEVELOPMENT_MATERIAL_FILE_IMMUTABLE")
        versions = cls._ensure_attachment_mutable(attachment, request)
        before = attachment_snapshot(attachment)
        changed = any(getattr(attachment, key) != value for key, value in data.items())
        for key, value in data.items():
            setattr(attachment, key, value)
        attachment.save()
        if changed:
            from ..development_materials.services import bump
            for workspace in material_workspaces:
                bump(workspace)
            for version in versions:
                if version.deleted_at is None and version.branch.deleted_at is None:
                    VersionVerificationService.reset_locked(version, request=request)
        record_audit_change(
            request, object_type="attachment", object_id=attachment.pk, action="update",
            summary=attachment.original_name, before=before, after=attachment_snapshot(attachment),
        )
        return attachment

    @classmethod
    @transaction.atomic
    def delete(cls, *, attachment, request):
        material_workspaces = cls.lock_materials(request, attachment=attachment)
        attachment = cls._lock_active_attachment(attachment)
        cls.check_material_locks(attachment, material_workspaces)
        if attachment.development_material_links.exists():
            raise DomainError("开发资料文件请从所在目录删除，避免影响其他关联", code="DEVELOPMENT_MATERIAL_DELETE_FROM_FOLDER", status_code=409)
        versions = cls._ensure_attachment_mutable(attachment, request)
        before = attachment_snapshot(attachment)
        attachment.deleted_at = timezone.now()
        attachment.save(update_fields=["deleted_at"])
        for version in versions:
            if version.deleted_at is None and version.branch.deleted_at is None:
                VersionVerificationService.reset_locked(version, request=request)
        StorageAdapter.delete(attachment.storage_key)
        record_audit_change(
            request, object_type="attachment", object_id=attachment.pk, action="delete",
            summary=attachment.original_name, before=before,
        )

    @classmethod
    @transaction.atomic
    def unlink(cls, *, attachment, entity_type: str, entity_id: int, request):
        material_workspaces = cls.lock_materials(request, attachment=attachment, entity_type=entity_type, entity_id=entity_id)
        lock_attachment_projects(entity_type=entity_type, entity_id=entity_id)
        attachment = cls._lock_active_attachment(attachment, version_id=entity_id if entity_type == "version" else None)
        cls.check_material_locks(attachment, material_workspaces)
        if entity_type != "developmentMaterialFolder":
            cls._ensure_attachment_mutable(attachment, request)
        before = attachment_snapshot(attachment)
        if entity_type == "requirement":
            links = RequirementAttachment.objects.filter(attachment=attachment, requirement_id=entity_id)
        elif entity_type == "softwareDefect":
            links = SoftwareDefectAttachment.objects.filter(
                attachment=attachment, software_defect_id=entity_id,
            )
        elif entity_type == "task":
            task = ProjectTask.objects.filter(pk=entity_id).select_related("project").first()
            if task is not None:
                cls._ensure_project_mutable(task.project)
            links = TaskAttachment.objects.filter(attachment=attachment, task_id=entity_id)
        elif entity_type == "stageOutput":
            output = ProjectStageOutput.objects.filter(pk=entity_id).select_related("project_stage__project").first()
            if output is not None:
                cls._ensure_project_mutable(output.project_stage.project)
            links = StageOutputAttachment.objects.filter(attachment=attachment, stage_output_id=entity_id)
        elif entity_type == "version":
            version = VersionVerificationService.lock(entity_id)
            require_branch_write(request, version.branch)
            cls._ensure_version_mutable(version)
            links = VersionAttachment.objects.filter(attachment=attachment, version_log_id=entity_id)
        elif entity_type == "developmentMaterialFolder":
            links = DevelopmentMaterialAttachment.objects.filter(
                attachment=attachment, folder_id=entity_id, folder__deleted_at__isnull=True,
            )
        else:
            raise DomainError("不支持的附件关联类型", code="ATTACHMENT_ENTITY_TYPE_INVALID")

        if entity_type == "developmentMaterialFolder" and not links.exists():
            raise DomainError("文件不在当前开发资料目录中", code="DEVELOPMENT_MATERIAL_FILE_NOT_FOUND", status_code=404)
        removed_attachment_ids, _soft_deleted_ids = cls.remove_links(links)
        if entity_type == "developmentMaterialFolder":
            cls.clean_material_orphans(_soft_deleted_ids)
            from ..development_materials.services import bump
            for workspace in material_workspaces:
                bump(workspace)
        invalidate_attachment_access(request)
        if attachment.pk not in removed_attachment_ids:
            return
        if entity_type == "version":
            VersionVerificationService.reset_locked(version, request=request)
            VersionAttachmentRetentionService.reconcile()
        record_audit_change(
            request, object_type="attachment", object_id=attachment.pk, action="unlink",
            summary=attachment.original_name, before=before, after=attachment_snapshot(attachment),
        )
