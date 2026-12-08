from django.db.models import CharField, Exists, OuterRef, Q
from django.db.models.functions import Cast

from ..audit.models import AuditLog


TEMPLATE_SYNC_SUMMARY_PREFIX = "模板同步："
USER_EDIT_SNAPSHOT_KEYS = frozenset({
    "stage", "name", "description", "detail", "fixed", "assignee", "status",
    "risk", "progress", "dueDate", "completedAt", "completedByUserId",
    "requirements", "attachments",
})


def task_modification_queryset(queryset):
    audit_rows = AuditLog.objects.filter(
        object_type="task",
        object_id=Cast(OuterRef("pk"), output_field=CharField()),
    )
    changed_fields = Q()
    for field in USER_EDIT_SNAPSHOT_KEYS:
        changed_fields |= Q(before_values__has_key=field) | Q(after_values__has_key=field)

    return queryset.annotate(
        _task_has_user_edit=Exists(
            audit_rows.filter(action="update")
            .exclude(summary__startswith=TEMPLATE_SYNC_SUMMARY_PREFIX)
            .filter(changed_fields)
        ),
        _task_has_manual_create=Exists(
            audit_rows.filter(action="create")
            .exclude(summary__startswith=TEMPLATE_SYNC_SUMMARY_PREFIX)
        ),
        _task_has_legacy_update=Exists(
            audit_rows.filter(action="update", detail_version=0)
            .exclude(summary__startswith=TEMPLATE_SYNC_SUMMARY_PREFIX)
        ),
    )


def attach_task_modification_flags(tasks):
    tasks = list(tasks)
    if not tasks:
        return tasks

    from .models import ProjectTask

    rows = task_modification_queryset(
        ProjectTask.objects.filter(pk__in=[task.pk for task in tasks])
    ).values(
        "pk", "_task_has_user_edit", "_task_has_manual_create",
        "_task_has_legacy_update",
    )
    flags_by_id = {row["pk"]: row for row in rows}
    for task in tasks:
        flags = flags_by_id.get(task.pk, {})
        for field in (
            "_task_has_user_edit", "_task_has_manual_create",
            "_task_has_legacy_update",
        ):
            setattr(task, field, bool(flags.get(field, False)))
    return tasks


def task_is_modified(task):
    if getattr(task, "_task_has_user_edit", False) or getattr(task, "_task_has_manual_create", False):
        return True

    has_legacy_update = getattr(task, "_task_has_legacy_update", False)
    return bool(
        has_legacy_update
        and task.created_at is not None
        and task.updated_at is not None
        and task.updated_at > task.created_at
    )
