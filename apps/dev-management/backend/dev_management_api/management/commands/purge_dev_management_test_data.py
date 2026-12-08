from __future__ import annotations

import json
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from ...attachments.models import (
    Attachment,
    RequirementAttachment,
    StageOutputAttachment,
    TaskAttachment,
    VersionAttachment,
)
from ...attachments.storage import StorageAdapter
from ...audit.models import AuditLog
from ...projects.models import (
    DevelopmentProject,
    ProjectParticipant,
    ProjectProgressLog,
    ProjectRequirement,
    ProjectStage,
    ProjectStageOutput,
    ProjectStageTransition,
)
from ...requirements.models import DevelopmentRequirement
from ...tasks.models import ProjectTask, TaskRequirement
from ...versions.models import VersionBranch, VersionLog, VersionRequirement


class Command(BaseCommand):
    help = "Delete dev-management test business data while preserving templates, permissions, and audit history."

    def add_arguments(self, parser):
        parser.add_argument("--confirm", action="store_true", help="Perform the destructive cleanup.")
        parser.add_argument("--actor-user-id", default="system-maintenance")
        parser.add_argument(
            "--resume-manifest",
            help="Resume attachment deletion from a manifest created by an earlier run.",
        )

    @staticmethod
    def _counts():
        return {
            "requirements": DevelopmentRequirement.objects.count(),
            "projects": DevelopmentProject.objects.count(),
            "projectParticipants": ProjectParticipant.objects.count(),
            "projectRequirements": ProjectRequirement.objects.count(),
            "projectStages": ProjectStage.objects.count(),
            "projectStageOutputs": ProjectStageOutput.objects.count(),
            "projectStageTransitions": ProjectStageTransition.objects.count(),
            "projectProgressLogs": ProjectProgressLog.objects.count(),
            "tasks": ProjectTask.objects.count(),
            "taskRequirements": TaskRequirement.objects.count(),
            "versionBranches": VersionBranch.objects.count(),
            "versions": VersionLog.objects.count(),
            "versionRequirements": VersionRequirement.objects.count(),
            "attachments": Attachment.objects.count(),
            "requirementAttachments": RequirementAttachment.objects.count(),
            "taskAttachments": TaskAttachment.objects.count(),
            "stageOutputAttachments": StageOutputAttachment.objects.count(),
            "versionAttachments": VersionAttachment.objects.count(),
        }

    @staticmethod
    def _manifest_dir() -> Path:
        return Path(settings.MEDIA_ROOT).resolve() / "purge-manifests"

    @classmethod
    def _validated_manifest_path(cls, value) -> Path:
        path = Path(value).resolve()
        manifest_dir = cls._manifest_dir()
        if manifest_dir not in path.parents or path.suffix != ".json":
            raise CommandError("恢复清单必须位于媒体目录的 purge-manifests 子目录中")
        if not path.is_file():
            raise CommandError("恢复清单不存在")
        return path

    @staticmethod
    def _write_manifest(path: Path, payload: dict):
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    @staticmethod
    def _manifest_attachment_ids(payload: dict) -> list[int]:
        result = []
        for row in payload.get("attachments", []):
            try:
                attachment_id = int(row.get("id"))
            except (AttributeError, TypeError, ValueError):
                continue
            if attachment_id > 0:
                result.append(attachment_id)
        return result

    @classmethod
    def _prepare_resume(cls, path: Path, payload: dict):
        attachment_ids = cls._manifest_attachment_ids(payload)
        if attachment_ids and Attachment.objects.filter(pk__in=attachment_ids).exists():
            raise CommandError("清单中的附件记录仍存在，不能删除文件")

        status = str(payload.get("status") or "").strip()
        if status in {"database_completed", "files_pending", "completed"}:
            return
        if status == "prepared" and not any(cls._counts().values()):
            payload["status"] = "database_completed"
            payload["updatedAt"] = timezone.now().isoformat()
            cls._write_manifest(path, payload)
            return
        raise CommandError("清单对应的数据库清理尚未完成，不能删除附件文件")

    def _delete_files(self, path: Path, payload: dict):
        remaining = []
        for storage_key in payload.get("remainingStorageKeys", []):
            try:
                StorageAdapter.delete(storage_key)
            except Exception as exc:  # Keep every failed key resumable.
                remaining.append({"storageKey": storage_key, "error": str(exc)})
        payload["remainingStorageKeys"] = [item["storageKey"] for item in remaining]
        payload["fileErrors"] = remaining
        payload["status"] = "completed" if not remaining else "files_pending"
        payload["updatedAt"] = timezone.now().isoformat()
        self._write_manifest(path, payload)
        if remaining:
            raise CommandError(f"{len(remaining)} 个附件文件删除失败，可使用 --resume-manifest 重试")

    def handle(self, *args, **options):
        confirmed = bool(options["confirm"])
        resume_value = str(options.get("resume_manifest") or "").strip()
        if resume_value:
            if not confirmed:
                raise CommandError("恢复文件清理也必须提供 --confirm")
            path = self._validated_manifest_path(resume_value)
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise CommandError("恢复清单无法读取或格式错误") from exc
            if not isinstance(payload, dict):
                raise CommandError("恢复清单格式错误")
            self._prepare_resume(path, payload)
            self._delete_files(path, payload)
            self.stdout.write(self.style.SUCCESS(f"附件文件清理完成：{path}"))
            return

        counts = self._counts()
        self.stdout.write(json.dumps(counts, ensure_ascii=False, sort_keys=True))
        if not confirmed:
            self.stdout.write(self.style.WARNING("DRY RUN：未提供 --confirm，没有删除任何数据或文件。"))
            return

        attachment_rows = list(Attachment.objects.order_by("id").values("id", "storage_key"))
        manifest_dir = self._manifest_dir()
        manifest_dir.mkdir(parents=True, exist_ok=True)
        timestamp = timezone.now().strftime("%Y%m%dT%H%M%S%fZ")
        path = manifest_dir / f"purge-{timestamp}.json"
        payload = {
            "status": "prepared",
            "createdAt": timezone.now().isoformat(),
            "counts": counts,
            "attachments": attachment_rows,
            "remainingStorageKeys": [row["storage_key"] for row in attachment_rows if row["storage_key"]],
        }
        self._write_manifest(path, payload)

        with transaction.atomic():
            while VersionBranch.objects.exists():
                leaf_ids = list(
                    VersionBranch.objects.filter(child_branches__isnull=True).values_list("id", flat=True)
                )
                if not leaf_ids:
                    raise CommandError("版本线存在循环引用，无法安全清理")
                VersionLog.objects.filter(branch_id__in=leaf_ids).delete()
                VersionBranch.objects.filter(id__in=leaf_ids).delete()
            DevelopmentProject.objects.all().delete()
            DevelopmentRequirement.objects.all().delete()
            Attachment.objects.all().delete()
            AuditLog.objects.create(
                object_type="data_cleanup",
                object_id=timestamp,
                object_label_snapshot="开发管理测试数据清理",
                action="delete",
                summary="已清理测试业务数据和附件记录",
                actor_user_id=str(options.get("actor_user_id") or "system-maintenance")[:64],
                actor_name_snapshot="系统维护",
                before_values=counts,
                after_values={key: 0 for key in counts},
                detail_version=1,
                request_id=f"purge-{timestamp}"[:128],
            )

        payload["status"] = "database_completed"
        payload["updatedAt"] = timezone.now().isoformat()
        self._write_manifest(path, payload)
        self._delete_files(path, payload)
        self.stdout.write(self.style.SUCCESS(f"测试业务数据和附件文件清理完成：{path}"))
