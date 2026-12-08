"""Project mutations lock the parent before stages, tasks, outputs or attachments."""
from functools import wraps

from django.db import transaction

from .models import DevelopmentProject
from ..shared.exceptions import DomainError


def lock_project(project_id):
    project = DevelopmentProject.objects.select_for_update().filter(pk=project_id, deleted_at__isnull=True).first()
    if project is None:
        raise DomainError("项目不存在或已删除", code="PROJECT_NOT_FOUND", status_code=404)
    return project


def project_mutation(function):
    @wraps(function)
    @transaction.atomic
    def locked(*args, **kwargs):
        entity = next((kwargs[key] for key in ("project", "stage", "output", "link", "task") if key in kwargs), None)
        if entity is None:
            project_id = kwargs["data"].get("project_id")
        elif "project" in kwargs:
            project_id = entity.pk
        elif "stage" in kwargs or "task" in kwargs:
            project_id = entity.project_id
        elif "output" in kwargs:
            project_id = entity.project_stage.project_id
        else:
            project_id = entity.stage_output.project_stage.project_id
        project = lock_project(project_id)
        if "project" in kwargs:
            kwargs["project"] = project
        # Objects supplied by views may have been read before a concurrent sync.
        for key in ("stage", "output", "link", "task"):
            if key not in kwargs:
                continue
            original = kwargs[key]
            fresh = type(original).objects.filter(pk=original.pk).first()
            if fresh is None or getattr(fresh, "deleted_at", None) is not None:
                raise DomainError("节点内容已变化，请刷新后重试", code="PROJECT_CONTENT_CHANGED", status_code=409)
            kwargs[key] = fresh
        return function(*args, **kwargs)
    return locked


def lock_attachment_projects(*, entity_type=None, entity_id=None):
    from ..tasks.models import ProjectTask
    from .models import ProjectStageOutput

    project_ids = set()
    if entity_type == "projectWeeklyReportDraft":
        project_ids.add(int(entity_id))
    if entity_type == "task":
        project_ids.update(ProjectTask.objects.filter(pk=entity_id).values_list("project_id", flat=True))
    elif entity_type == "stageOutput":
        project_ids.update(ProjectStageOutput.objects.filter(pk=entity_id).values_list("project_stage__project_id", flat=True))
    for project_id in sorted(project_ids):
        lock_project(project_id)
