from __future__ import annotations

from django.db import transaction
from django.db.models import Prefetch

from .models import (
    ProjectTemplate,
    ProjectTemplateOutput,
    ProjectTemplateStage,
    ProjectTemplateTask,
    lifecycle_period_for_sequence,
)
from ..shared.audit import record_audit_change
from ..shared.audit_snapshots import template_snapshot
from ..shared.exceptions import DomainError
from ..shared.services import actor_id


class TemplateService:
    @staticmethod
    def locked_template(template):
        item = ProjectTemplate.objects.select_for_update().filter(pk=template.pk).first()
        if item is None:
            raise DomainError("项目模板不存在或已删除", code="TEMPLATE_NOT_FOUND", status_code=404)
        return item

    @staticmethod
    def queryset(filters=None):
        filters = filters or {}
        if filters.get("include") == "summary":
            queryset = ProjectTemplate.objects.prefetch_related(Prefetch(
                "stages", queryset=ProjectTemplateStage.objects.order_by("sequence_no", "id"),
            ))
        else:
            queryset = ProjectTemplate.objects.prefetch_related("stages__tasks", "stages__outputs")
        if filters.get("projectType"):
            queryset = queryset.filter(project_type=filters["projectType"])
        if filters.get("active") is not None:
            queryset = queryset.filter(is_active=str(filters["active"]).lower() in {"1", "true", "yes"})
        return queryset.order_by("project_type", "-revision", "id")

    @staticmethod
    def replace_stages(template, stages):
        def require_unique(values, message):
            seen = set()
            for value in values:
                if value in seen:
                    raise DomainError(message, code="TEMPLATE_DEFINITION_CONFLICT")
                seen.add(value)

        require_unique(
            (stage["stage_key"] for stage in stages),
            "节点对应关系重复，请重新打开节点编辑后重试。",
        )
        require_unique(
            (stage.get("sequence_no", index) for index, stage in enumerate(stages, start=1)),
            "节点顺序重复，请刷新模板后重试。",
        )
        for stage in stages:
            for field, key, label in (("tasks", "task_key", "任务"), ("outputs", "output_key", "成果")):
                require_unique(
                    (item[key] for item in stage.get(field, [])),
                    f"节点“{stage['name']}”中的{label}对应关系重复，请重新打开节点编辑后重试。",
                )
        template.stages.all().delete()
        for index, raw_stage_data in enumerate(stages, start=1):
            stage_data = dict(raw_stage_data)
            task_data = stage_data.pop("tasks", [])
            output_data = stage_data.pop("outputs", [])
            stage_data.setdefault("sequence_no", index)
            stage_data.setdefault(
                "lifecycle_period",
                lifecycle_period_for_sequence(stage_data["sequence_no"]),
            )
            stage = ProjectTemplateStage.objects.create(template=template, **stage_data)
            for task in task_data:
                ProjectTemplateTask.objects.create(template_stage=stage, **task)
            for output in output_data:
                ProjectTemplateOutput.objects.create(template_stage=stage, **output)

    @classmethod
    @transaction.atomic
    def create(cls, *, data, request):
        stages = data.pop("stages", [])
        data["created_by_user_id"] = actor_id(request)
        data["updated_by_user_id"] = actor_id(request)
        template = ProjectTemplate.objects.create(**data)
        cls.replace_stages(template, stages)
        record_audit_change(
            request, object_type="template", object_id=template.pk, action="create",
            summary=template.template_key, after=template_snapshot(template),
        )
        return template

    @classmethod
    @transaction.atomic
    def update(cls, *, template, data, request):
        template = cls.locked_template(template)
        expected_updated_at = data.pop("expected_updated_at", None)
        if expected_updated_at is not None and expected_updated_at != template.updated_at:
            raise DomainError(
                "项目模板已被修改，请刷新预览后重试。",
                code="TEMPLATE_UPDATE_CONFLICT", status_code=409,
            )
        before = template_snapshot(template)
        stages = data.pop("stages", None)
        data["updated_by_user_id"] = actor_id(request)
        for key, value in data.items():
            setattr(template, key, value)
        template.save()
        if stages is not None:
            cls.replace_stages(template, stages)
        record_audit_change(
            request, object_type="template", object_id=template.pk, action="update",
            summary=template.template_key, before=before, after=template_snapshot(template),
        )
        return template

    @classmethod
    @transaction.atomic
    def delete(cls, *, template, request):
        template = cls.locked_template(template)
        before = template_snapshot(template)
        template_id = template.pk
        template_key = template.template_key
        template.delete()
        record_audit_change(
            request, object_type="template", object_id=template_id, action="delete",
            summary=template_key, before=before,
        )
