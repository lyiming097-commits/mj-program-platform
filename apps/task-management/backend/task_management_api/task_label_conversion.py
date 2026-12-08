"""Irreversible detachment of task occurrences into independent labels.

Callers hold the workspace write lock. Shared arrangements are preserved; dates
are presentations of one task, never extra business originals. Retired content
and attachments remain available for audit, but cannot be referenced again.
"""

from django.utils import timezone

from .models import TaskItem, TaskTreeNode, TaskTodoCategory, TaskTodoTimelineVersion
from . import todo_timeline, task_timeline_periods


def detach_node(request, node):
    """Keep a real position and its children, replace its shared content."""
    from . import task_views as api
    old = node.task
    namespace = api.task_node_tree_namespace(node)
    label = TaskItem.objects.create(
        content=old.content, is_task=False, workflow_stage="", start_date=None,
        estimated_completion_date=None, completion_confirmation_required=False,
        origin_scope=namespace[0], origin_department_id=namespace[1],
        source_scope=namespace[0], source_department_id=namespace[1],
        source_user_id=namespace[2], source_view_id=namespace[3], original_node=node,
        personal_work_owner_id=api._personal_work_creation_owner(namespace),
        **api._default_task_initiator(request, namespace),
        created_by_user_id=api.request_user_id(request), created_by_name=api.request_user_name(request),
        actor_user_id=api.request_actor_id(request),
    )
    node.task = label
    node.display_type = "label"
    node.version += 1
    node.updated_by = api.request_actor_id(request)
    node.save(update_fields=["task", "display_type", "version", "updated_by", "updated_at"])
    return label


def detach_category(row, title, *, day=None, visible=True, subtree=False):
    row.name = title
    row.content_task_id = None
    row.display_type = "label"
    row.is_original = None
    row.label_before_start = False
    row.start_date = day or timezone.localdate()
    row.rolled_from_date = None
    row.keep_visible = visible
    row.keep_subtree = subtree


def _materialize_personal_dates(tasks, actor):
    """Keep each implicit original once before detaching shared task content."""
    for task in tasks:
        owner = task.personal_work_owner_id
        if not owner:
            continue
        todo_timeline.ensure_baseline(owner)
        categories, state = todo_timeline.state_for_date(owner, timezone.localdate())
        if any(getattr(row, "content_task_id", None) == task.pk for row in categories):
            continue
        placement = state.placements.get(task.pk)
        if placement and placement.get("hidden"):
            continue
        state.placements.setdefault(task.pk, {"inDay": True, "sortOrder": 100000})
        todo_timeline.save_state(owner, timezone.localdate(), categories, state, actor)


def demote_tasks(request, tasks, workspace, *, visible_overrides=None, effective_day=None):
    """Convert authorized originals, every real reference and every date atomically."""
    from . import task_views as api
    from .todo_daily import branch_refs

    tasks = {task.pk: task for task in tasks}
    if not tasks:
        return {}
    for task in tasks.values():
        if not api.can_delete_task(request, task, workspace):
            raise api.TaskDomainError("没有将任务本体转为标签的权限", code="TASK_CONVERT_FORBIDDEN", status=403)
    actor = api.request_actor_id(request)
    from .task_pool import detach_converted_tasks
    detach_converted_tasks(tasks)
    effective_day = effective_day or timezone.localdate()
    _materialize_personal_dates(tasks.values(), actor)
    from .timeline_queries import versions_for_tasks
    versions = list(versions_for_tasks(tasks, include_parents=True).select_for_update())
    needed = set(tasks)
    for version in versions:
        needed.update(int(pk) for pk in version.task_placements)
        needed.update(int(pk) for pk in version.assignments)
        needed.update(int(row["parentTaskId"]) for row in version.task_placements.values() if row.get("parentTaskId"))
        needed.update(int(row[key]) for row in version.categories
                      for key in ("contentTaskId", "parentTaskId") if row.get(key))
    content = {task.pk: task for task in api._task_queryset().filter(pk__in=needed)}
    changed_versions = []
    for version in versions:
        raw_ids = {int(row[key]) for row in version.categories
                   for key in ("contentTaskId", "parentTaskId") if row.get(key)}
        raw_ids.update(int(pk) for pk in version.task_placements)
        raw_ids.update(int(pk) for pk in version.assignments)
        raw_ids.update(int(row["parentTaskId"]) for row in version.task_placements.values() if row.get("parentTaskId"))
        if not raw_ids.intersection(tasks):
            continue
        categories, state = todo_timeline.state_from_version(version)
        day = version.effective_date
        active = {pk for pk, task in content.items() if task.is_task
                  and task_timeline_periods.visible_on(task, day, user_id=version.owner_user_id)}
        visible, _ = branch_refs(categories, state, content, set(content),
            lambda task: task.pk in active, keep_labels=True, day=day, active_ids=active)
        visible = (visible_overrides or {}).get((version.owner_user_id, day), visible)
        # A legacy task-id position is one dated appearance, not a new original.
        # Replace it with a label position and reattach every direct child.
        for pk, task in tasks.items():
            placement = state.placements.get(pk)
            has_children = any(row.parent_task_id == pk for row in categories) or any(
                row.get("parentTaskId") == pk for row in state.placements.values())
            if (placement and not placement.get("hidden")) or has_children:
                identity = TaskTodoCategory.objects.create(owner_user_id=version.owner_user_id,
                    name=task.content, created_by=actor, updated_by=actor)
                placement = placement or {}
                from types import SimpleNamespace
                row = SimpleNamespace(pk=identity.pk, name=task.content,
                    parent_id=placement.get("categoryId"), parent_task_id=placement.get("parentTaskId"),
                    parent_other=not placement.get("inDay") and not placement.get("categoryId") and not placement.get("parentTaskId"),
                    sort_order=placement.get("sortOrder", 0))
                detach_category(row, task.content, day=effective_day, visible=("task", pk) in visible,
                    subtree=("task", pk) in visible and pk in active)
                for child in categories:
                    if child.parent_task_id == pk:
                        child.parent_task_id, child.parent_id = None, identity.pk
                for child in state.placements.values():
                    if child.get("parentTaskId") == pk:
                        child["parentTaskId"], child["categoryId"] = None, identity.pk
                categories.append(row)
            state.placements.pop(pk, None)
            state.pop(pk, None)
        for row in categories:
            pk = getattr(row, "content_task_id", None)
            if pk in tasks:
                ref = ("category", row.pk)
                detach_category(row, tasks[pk].content, day=effective_day, visible=ref in visible,
                    subtree=ref in visible and pk in active)
        todo_timeline.validate_structure(categories, state)
        version.categories = [todo_timeline.category_payload(row) for row in categories]
        version.task_placements = {str(pk): value for pk, value in state.placements.items()}
        version.assignments = {str(pk): str(row["categoryId"]) for pk, row in state.placements.items()
                               if row.get("categoryId") and not row.get("hidden")}
        version.version += 1
        version.updated_by = actor
        version.save(update_fields=["categories", "task_placements", "assignments", "version", "updated_by", "updated_at"])
        changed_versions.append(version.pk)
    nodes = list(TaskTreeNode.objects.select_for_update().filter(task_id__in=tasks, is_deleted=False).select_related("task"))
    previous_tasks = {node.pk: node.task_id for node in nodes}
    replacements = {}
    for node in nodes:
        replacements[node.pk] = detach_node(request, node).pk
    for task in tasks.values():
        before = api._task_history_snapshot(task)
        task.is_deleted = True
        task.version += 1
        task.actor_user_id = actor
        task.save(update_fields=["is_deleted", "version", "actor_user_id", "updated_at"])
        api.record_history(request, target_type=api.TaskHistoryLog.TARGET_TASK,
            target_id=task.pk, target_name=task.content, action="task_converted_to_labels",
            action_label="转为独立标签", summary="本体与全部引用转为独立标签，原引用关系不再恢复",
            details={"before": before, "nodeIds": [str(node.pk) for node in nodes if previous_tasks[node.pk] == task.pk],
                     "timelineVersionIds": changed_versions})
    return replacements
