from __future__ import annotations
from ..access.external_people import prepare_business_person

from django.db import transaction
from django.utils import timezone

from .models import ProjectTask, TaskRequirement
from .modification import USER_EDIT_SNAPSHOT_KEYS, task_modification_queryset
from .completion import clear_completed_sort_order, synchronize_completion
from ..attachments.models import Attachment, TaskAttachment
from ..attachments.services import AttachmentService
from ..projects.models import DevelopmentProject, ProjectStage
from ..projects.locking import project_mutation
from ..requirements.models import DevelopmentRequirement
from ..shared.audit import audit_changes, record_audit_change
from ..shared.audit_snapshots import task_snapshot
from ..shared.exceptions import DomainError
from ..shared.services import actor_id, public_no
from ..shared.authentication import raw_request
from ..access.permission_service import (
    scope_attachment_queryset,
    scope_project_queryset,
    scope_requirement_queryset,
)


class TaskService:
    @staticmethod
    def _ensure_project_mutable(project):
        if project.deleted_at is not None:
            raise DomainError("项目不存在或已删除", code="PROJECT_NOT_FOUND", status_code=404)

    @staticmethod
    def queryset(filters=None):
        filters = filters or {}
        queryset = ProjectTask.objects.filter(
            deleted_at__isnull=True, project__deleted_at__isnull=True,
        ).select_related("project", "project_stage")
        for key, field in (("projectId", "project_id"), ("stageId", "project_stage_id"), ("status", "status"), ("assigneeUserId", "assignee_user_id"), ("risk", "risk_level")):
            if filters.get(key):
                queryset = queryset.filter(**{field: filters[key]})
        if filters.get("search"):
            from django.db.models import Q

            value = filters["search"]
            queryset = queryset.filter(Q(task_no__icontains=value) | Q(name__icontains=value) | Q(project__name__icontains=value))
        return task_modification_queryset(
            queryset.order_by("project_id", "project_stage__sequence_no", "sort_order", "id")
        )

    @staticmethod
    def _requirements(task, ids, request):
        if ids is None:
            return
        queryset = scope_requirement_queryset(
            raw_request(request),
            DevelopmentRequirement.objects.select_for_update().filter(pk__in=ids, deleted_at__isnull=True).order_by("pk"),
        )
        requirements = {item.pk: item for item in queryset}
        if len(requirements) != len(set(ids)):
            raise DomainError("关联硬件需求不存在或已删除", code="INVALID_TASK_REQUIREMENTS")
        TaskRequirement.objects.filter(task=task, requirement__isnull=False).exclude(requirement_id__in=ids).delete()
        for requirement_id in ids:
            TaskRequirement.objects.update_or_create(task=task, requirement=requirements[requirement_id], defaults={"relation_type": "实现", "created_by_user_id": actor_id(request)})

    @staticmethod
    def _attachments(task, ids, request):
        if ids is None:
            return
        queryset = scope_attachment_queryset(
            raw_request(request),
            Attachment.objects.filter(pk__in=ids, deleted_at__isnull=True),
        )
        attachments = {item.pk: item for item in queryset}
        if len(attachments) != len(set(ids)):
            raise DomainError("附件不存在或已删除", code="INVALID_ATTACHMENT_LINK")
        current_links = TaskAttachment.objects.filter(task=task)
        current_attachment_ids = set(current_links.values_list("attachment_id", flat=True))
        locked_attachments = AttachmentService.lock_for_link_changes(current_attachment_ids | set(ids), request=request)
        if any(
            attachment_id not in locked_attachments
            or locked_attachments[attachment_id].deleted_at is not None
            for attachment_id in ids
        ):
            raise DomainError("附件不存在或已删除", code="INVALID_ATTACHMENT_LINK")
        AttachmentService.remove_links(current_links.exclude(attachment_id__in=ids))
        for index, attachment_id in enumerate(ids):
            TaskAttachment.objects.update_or_create(
                task=task,
                attachment=locked_attachments[attachment_id],
                defaults={"sort_order": index},
            )

    @classmethod
    @project_mutation
    def create(cls, *, data, request):
        requirement_ids = data.pop("requirementIds", None)
        attachment_ids = data.pop("attachmentIds", None)
        project_id = data.pop("project_id", None)
        stage_id = data.pop("project_stage_id", None)
        project = scope_project_queryset(
            raw_request(request),
            DevelopmentProject.objects.filter(pk=project_id, deleted_at__isnull=True),
        ).first()
        if project is None:
            raise DomainError("项目不存在", code="PROJECT_NOT_FOUND", status_code=404)
        TaskService._ensure_project_mutable(project)
        stage = ProjectStage.objects.filter(pk=stage_id, project=project).first() if stage_id else (project.current_stage or project.stages.order_by("sequence_no", "id").first())
        if stage is None:
            raise DomainError("项目尚未配置阶段", code="PROJECT_HAS_NO_STAGES", status_code=409)
        data["project"] = project
        data["project_stage"] = stage
        first_stage_id = project.stages.order_by("sequence_no", "id").values_list("pk", flat=True).first()
        if "due_date" not in data and stage.pk == first_stage_id:
            data["due_date"] = stage.planned_due_date
        data.setdefault("task_no", public_no("T"))
        data["created_by_user_id"] = actor_id(request)
        data["updated_by_user_id"] = actor_id(request)
        task = ProjectTask(**data)
        prepare_business_person(data, request, id_field="assignee_user_id", name_field="assignee_name_snapshot")
        task.assignee_user_id = data.get("assignee_user_id", "")
        task.assignee_name_snapshot = data.get("assignee_name_snapshot", "")
        synchronize_completion(task, operator_id=actor_id(request))
        task.save()
        cls._requirements(task, requirement_ids, request)
        cls._attachments(task, attachment_ids, request)
        record_audit_change(
            request, object_type="task", object_id=task.pk, action="create",
            summary=task.name, after=task_snapshot(task),
        )
        task._task_has_user_edit = False
        task._task_has_manual_create = True
        task._task_has_legacy_update = False
        return task

    @classmethod
    @project_mutation
    def update(cls, *, task, data, request):
        task = task_modification_queryset(
            ProjectTask.objects.select_for_update(of=("self",)).select_related("project").filter(
                pk=task.pk, deleted_at__isnull=True,
            )
        ).first()
        if task is None:
            raise DomainError("任务不存在或已删除", code="TASK_NOT_FOUND", status_code=404)
        cls._ensure_project_mutable(task.project)
        if "is_fixed" in data and data["is_fixed"] != task.is_fixed:
            raise DomainError("任务固定属性只能通过模板同步调整", code="TASK_FIXED_ATTRIBUTE_IMMUTABLE", status_code=409)
        before = task_snapshot(task)
        requirement_ids = data.pop("requirementIds", None)
        attachment_ids = data.pop("attachmentIds", None)
        requested_project_id = data.pop("project_id", None)
        if requested_project_id is not None and int(requested_project_id) != int(task.project_id):
            raise DomainError(
                "任务不能跨项目移动",
                code="TASK_PROJECT_IMMUTABLE",
                status_code=409,
            )
        stage_id = data.pop("project_stage_id", None)
        if stage_id is not None:
            stage = task.project.stages.filter(pk=stage_id).first()
            if stage is None:
                raise DomainError("任务所属阶段不存在", code="STAGE_NOT_FOUND", status_code=404)
            if stage.pk != task.project_stage_id:
                clear_completed_sort_order(task)
                task.task_group = None
            data["project_stage"] = stage
        data["updated_by_user_id"] = actor_id(request)
        old_status = task.status
        prepare_business_person(data, request, task, id_field="assignee_user_id", name_field="assignee_name_snapshot")
        for key, value in data.items():
            setattr(task, key, value)
        synchronize_completion(task, previous_status=old_status, operator_id=actor_id(request))
        task.save()
        cls._requirements(task, requirement_ids, request)
        cls._attachments(task, attachment_ids, request)
        after = task_snapshot(task)
        changed_before, changed_after = audit_changes(before, after)
        record_audit_change(
            request, object_type="task", object_id=task.pk, action="update",
            summary=task.name, before=before, after=after,
        )
        changed_fields = set(changed_before) | set(changed_after)
        if changed_fields & USER_EDIT_SNAPSHOT_KEYS:
            task._task_has_user_edit = True
        return task

    @classmethod
    @project_mutation
    def delete(cls, *, task, request):
        cls._ensure_project_mutable(task.project)
        if task.is_fixed:
            raise DomainError("固定任务不能删除", code="FIXED_TASK_CANNOT_BE_DELETED", status_code=409)
        before = task_snapshot(task)
        task.deleted_at = timezone.now()
        task.updated_by_user_id = actor_id(request)
        task.save(update_fields=["deleted_at", "updated_by_user_id", "updated_at"])
        record_audit_change(
            request, object_type="task", object_id=task.pk, action="delete",
            summary=task.name, before=before,
        )
