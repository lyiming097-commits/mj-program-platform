from __future__ import annotations

from datetime import date, timedelta
import uuid

from django.db import connection, transaction
from django.db.models import F, Q
from django.utils import timezone

from ..access.models import AppGeneralConfiguration
from ..audit.models import AuditLog
from ..shared.audit import record_audit_change
from ..shared.exceptions import DomainError
from ..shared.services import actor_id
from ..versions.models import VersionLog
from .models import Attachment, VersionAttachment
from .storage import StorageAdapter


RETENTION_DAYS = 60


class VersionAttachmentRetentionService:
    MIN_RETAINED_VERSIONS = 1
    MAX_RETAINED_VERSIONS = 10_000
    PURGE_BATCH_SIZE = 100

    @classmethod
    def configuration(cls, *, lock: bool = False) -> AppGeneralConfiguration:
        queryset = AppGeneralConfiguration.objects
        if lock:
            queryset = queryset.select_for_update()
        config, _created = queryset.get_or_create(pk=AppGeneralConfiguration.SINGLETON_PK)
        return config

    @staticmethod
    def configuration_values(config: AppGeneralConfiguration) -> dict:
        return {
            "enabled": config.version_attachment_retention_enabled,
            "retainedVersionCount": config.retained_version_count,
        }

    @classmethod
    def ranked_version_ids(cls, *, prospective_version_id: int | None = None) -> list[int]:
        queryset = VersionLog.objects.filter(
            deleted_at__isnull=True,
            branch__deleted_at__isnull=True,
            attachment_links__attachment__isnull=False,
            attachment_links__attachment__deleted_at__isnull=True,
            attachment_links__retention_purged_at__isnull=True,
        )
        existing_ids = list(
            queryset.order_by(
                F("release_date").desc(nulls_last=True),
                F("created_at").desc(),
                F("id").desc(),
            ).values_list("id", flat=True).distinct()
        )
        if prospective_version_id is None or prospective_version_id in existing_ids:
            return existing_ids
        prospective = VersionLog.objects.filter(
            pk=prospective_version_id,
            deleted_at__isnull=True,
            branch__deleted_at__isnull=True,
        ).values("id", "release_date", "created_at").first()
        if prospective is None:
            return existing_ids
        rows = list(
            VersionLog.objects.filter(pk__in=existing_ids).values("id", "release_date", "created_at")
        )
        rows.append(prospective)
        rows.sort(
            key=lambda item: (
                item["release_date"] is not None,
                item["release_date"] or date.min,
                item["created_at"],
                item["id"],
            ),
            reverse=True,
        )
        return [item["id"] for item in rows]

    @classmethod
    def ensure_upload_allowed(cls, version: VersionLog) -> None:
        config = cls.configuration()
        if not config.version_attachment_retention_enabled:
            return
        ranked_ids = cls.ranked_version_ids(prospective_version_id=version.pk)
        try:
            rank = ranked_ids.index(version.pk) + 1
        except ValueError:
            rank = len(ranked_ids) + 1
        if rank > config.retained_version_count:
            raise DomainError(
                "该版本位于附件保留窗口之外，请先在通用设置中扩大保留版本数",
                code="VERSION_ATTACHMENT_OUTSIDE_RETENTION_WINDOW",
                status_code=409,
            )

    @classmethod
    def _reconcile_locked(cls, config: AppGeneralConfiguration, *, now=None) -> dict:
        now = now or timezone.now()
        ranked_ids = cls.ranked_version_ids()
        retained_ids = set(
            ranked_ids[: config.retained_version_count]
            if config.version_attachment_retention_enabled
            else ranked_ids
        )

        restorable = VersionAttachment.objects.filter(
            attachment__isnull=False,
            attachment__deleted_at__isnull=True,
            version_log__deleted_at__isnull=True,
            version_log__branch__deleted_at__isnull=True,
            retention_purged_at__isnull=True,
        )
        restored = restorable.filter(
            version_log_id__in=retained_ids,
            retention_deleted_at__isnull=False,
        ).update(retention_deleted_at=None)

        outside = VersionAttachment.objects.filter(
            attachment__isnull=False,
            attachment__deleted_at__isnull=True,
            retention_deleted_at__isnull=True,
            retention_purged_at__isnull=True,
        ).filter(
            Q(version_log__deleted_at__isnull=False)
            | Q(version_log__branch__deleted_at__isnull=False)
            | ~Q(version_log_id__in=retained_ids)
        )
        deleted = outside.update(retention_deleted_at=now)
        return {
            "rankedVersionIds": ranked_ids,
            "retainedVersionIds": list(retained_ids),
            "restoredAttachmentCount": restored,
            "pendingDeletionAttachmentCount": deleted,
        }

    @classmethod
    @transaction.atomic
    def reconcile(cls) -> dict:
        config = cls.configuration(lock=True)
        return cls._reconcile_locked(config)

    @classmethod
    def snapshot(cls, config: AppGeneralConfiguration | None = None) -> dict:
        config = config or cls.configuration()
        return {
            "revision": str(config.revision),
            "versionAttachmentRetention": cls.configuration_values(config),
            "updatedByUserId": config.updated_by_user_id,
            "updatedAt": config.updated_at.isoformat() if config.updated_at else "",
        }

    @classmethod
    def _validate_values(cls, values: dict) -> dict:
        if not isinstance(values, dict):
            raise DomainError("滑动保留附件数配置格式错误", code="INVALID_GENERAL_CONFIGURATION")
        enabled = values.get("enabled")
        if not isinstance(enabled, bool):
            raise DomainError("启用状态必须为布尔值", code="INVALID_GENERAL_CONFIGURATION")
        try:
            retained_count = int(values.get("retainedVersionCount"))
        except (TypeError, ValueError) as exc:
            raise DomainError("保留版本数必须为整数", code="INVALID_GENERAL_CONFIGURATION") from exc
        if not cls.MIN_RETAINED_VERSIONS <= retained_count <= cls.MAX_RETAINED_VERSIONS:
            raise DomainError("保留版本数必须在 1 到 10000 之间", code="INVALID_GENERAL_CONFIGURATION")
        return {
            "enabled": enabled,
            "retainedVersionCount": retained_count,
        }

    @classmethod
    @transaction.atomic
    def update_configuration(cls, *, values: dict, expected_revision: str, request) -> dict:
        normalized = cls._validate_values(values)
        config = cls.configuration(lock=True)
        if str(config.revision) != str(expected_revision):
            raise DomainError("附件保留配置已发生变化，请刷新后重试", code="REVISION_CONFLICT", status_code=409)
        before = cls.configuration_values(config)
        after = dict(normalized)
        if before != after:
            config.version_attachment_retention_enabled = after["enabled"]
            config.retained_version_count = after["retainedVersionCount"]
            config.updated_by_user_id = actor_id(request)
            config.revision += 1
            config.save()
            cls._reconcile_locked(config)
            record_audit_change(
                request,
                object_type="general_configuration",
                object_id=config.pk,
                action="update",
                summary="滑动保留附件数",
                before={"versionAttachmentRetention": before},
                after={"versionAttachmentRetention": after},
            )
        return cls.snapshot(config)

    @staticmethod
    def _has_other_links(attachment_id: int, *, excluding_version_link_id: int) -> bool:
        attachment = Attachment.objects.filter(pk=attachment_id).first()
        if attachment is None:
            return False
        return (
            attachment.requirement_links.filter(requirement__deleted_at__isnull=True).exists()
            or attachment.software_defect_links.filter(
                software_defect__deleted_at__isnull=True,
            ).exists()
            or attachment.task_links.filter(task__deleted_at__isnull=True).exists()
            or attachment.stage_output_links.filter(
                stage_output__project_stage__project__deleted_at__isnull=True,
            ).exists()
            or attachment.version_links.exclude(pk=excluding_version_link_id).exists()
            or attachment.development_material_links.exists()
        )

    @staticmethod
    def capture_attachment_metadata(link: VersionAttachment) -> None:
        attachment = link.attachment
        if attachment is None:
            return
        values = {
            "original_name_snapshot": attachment.original_name,
            "content_type_snapshot": attachment.content_type,
            "size_bytes_snapshot": attachment.size_bytes,
            "category_snapshot": attachment.category,
            "uploaded_at_snapshot": attachment.uploaded_at,
            "uploaded_by_user_id_snapshot": attachment.uploaded_by_user_id,
            "uploaded_by_name_snapshot": attachment.uploaded_by_name_snapshot,
        }
        changed_fields = []
        for field, value in values.items():
            if getattr(link, field) != value:
                setattr(link, field, value)
                changed_fields.append(field)
        if changed_fields:
            link.save(update_fields=changed_fields)

    @classmethod
    def _due_queryset(cls, *, now):
        threshold = now - timedelta(days=RETENTION_DAYS)
        return VersionAttachment.objects.filter(
            attachment__isnull=False,
            retention_deleted_at__lte=threshold,
            retention_purged_at__isnull=True,
        )

    @classmethod
    @transaction.atomic
    def purge_batch(cls, *, batch_size: int = PURGE_BATCH_SIZE) -> dict:
        batch_size = max(1, min(int(batch_size or cls.PURGE_BATCH_SIZE), cls.PURGE_BATCH_SIZE))
        config = cls.configuration(lock=True)
        cls._reconcile_locked(config)
        now = timezone.now()
        due = cls._due_queryset(now=now).order_by("retention_deleted_at", "id")
        if connection.features.has_select_for_update_skip_locked:
            due = due.select_for_update(skip_locked=True)
        else:
            due = due.select_for_update()
        links = list(due.select_related("attachment")[:batch_size])
        removed_links = 0
        removed_files = 0
        failed = 0
        bytes_removed = 0
        for link in links:
            attachment = link.attachment
            if attachment is None:
                continue
            cls.capture_attachment_metadata(link)
            shared = cls._has_other_links(attachment.pk, excluding_version_link_id=link.pk)
            if not shared and attachment.deleted_at is None:
                try:
                    StorageAdapter.delete(attachment.storage_key)
                except Exception:
                    failed += 1
                    continue
                removed_files += 1
                bytes_removed += attachment.size_bytes

            link.attachment = None
            link.retention_purged_at = now
            link.save(update_fields=["attachment", "retention_purged_at"])
            removed_links += 1
            if not shared:
                attachment.delete()

        has_more = cls._due_queryset(now=now).exists()
        if links:
            AuditLog.objects.create(
                object_type="version_attachment_retention",
                object_id="batch",
                object_label_snapshot="版本附件异步清理",
                action="purge_batch",
                summary=f"清理关联 {removed_links} 条，文件 {removed_files} 个，失败 {failed} 个",
                after_values={
                    "removedLinks": removed_links,
                    "removedFiles": removed_files,
                    "failed": failed,
                    "bytesRemoved": bytes_removed,
                    "hasMore": has_more,
                },
                detail_version=1,
                request_id=uuid.uuid4().hex,
            )
        return {
            "processed": len(links),
            "removedLinks": removed_links,
            "removedFiles": removed_files,
            "failed": failed,
            "bytesRemoved": bytes_removed,
            "hasMore": has_more,
        }
