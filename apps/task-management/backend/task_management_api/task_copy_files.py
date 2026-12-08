"""Validate independent-copy sources before and inside the workspace lock."""
from collections import defaultdict
from functools import wraps

from .models import TaskAttachment, TaskTreeNode
from .task_permissions import TaskDomainError


class PreparedCopyFiles:
    def __init__(self):
        self.slots = defaultdict(list)
        self.created = []

    def prepare(self, task):
        # Body images are inline data URLs. Independent attachments, unlike
        # title/body, are not inherited by the new task.
        self.slots[task.pk].append((task.version, {}))

    def take(self, task):
        slots = self.slots.get(task.pk)
        if not slots:
            raise TaskDomainError("复制来源已变化，请重新复制", code="TASK_COPY_SOURCE_CHANGED", status=409)
        version, files = slots.pop()
        if version != task.version:
            raise TaskDomainError("复制来源已变化，请重新复制", code="TASK_COPY_SOURCE_CHANGED", status=409)
        return files

    def cleanup(self):
        # Keep committed attachments even if response serialization failed.
        retained = set(TaskAttachment.objects.filter(file__in=[name for _, name in self.created])
                       .values_list("file", flat=True))
        for storage, name in self.created:
            if name not in retained:
                storage.delete(name)


def _sources(api, request, payload, timeline):
    if not timeline:
        _, specs = api._batch_transfer_source_specs(payload)
        result = []
        for spec in specs:
            if spec["kind"] == "category":
                root = api._category_from_id(spec["id"], for_update=False)
                kind = "category"
            else:
                root = api._task_node_by_id(spec["id"], for_update=False)
                kind = "node"
            rows = api._locked_active_mixed_subtree(kind, root, for_update=False) \
                if payload.get("includeDescendants", True) else [(kind, root, None)]
            result.extend(row.task_id for row_kind, row, _ in rows
                          if row_kind == "node" and row.display_type == TaskTreeNode.DISPLAY_TASK)
        return result
    from . import todo_timeline, todo_structure
    day = todo_timeline.effective_date(payload.get("sourceDate") or payload.get("effectiveDate"))
    daily = payload.get("sourceDailyArrangement", payload.get("dailyArrangement")) is True
    user_id = api.request_user_id(request)
    categories, assignments = todo_timeline.state_for_date(user_id, day, daily=daily)
    by_id = {row.pk: row for row in categories}
    raw = payload.get("sources")
    if not isinstance(raw, list) or not 1 <= len(raw) <= 100:
        raise TaskDomainError("请选择要操作的节点", code="INVALID_TODO_NODE")
    frontier = []
    for row in raw:
        if not isinstance(row, dict) or row.get("kind") not in ("task", "category"):
            raise TaskDomainError("无效的时序节点", code="INVALID_TODO_NODE")
        frontier.append(("incoming" if row.get("incomingEntry") else row["kind"],
                         api._parse_optional_id(row.get("id"), field="时序节点ID")))
    day_ids = payload.get("dayTaskIds", [])
    if not isinstance(day_ids, list) or len(day_ids) > 5000:
        raise TaskDomainError("无效的时序任务列表", code="INVALID_TODO_NODE")
    day_ids = {api._parse_optional_id(value, field="时序任务ID") for value in day_ids}
    needed = {pk for kind, pk in frontier if kind in {"task", "incoming"}}
    content_ids = {row.content_task_id for row in categories if getattr(row, "content_task_id", None)}
    parent_ids = {row.parent_task_id for row in categories if row.parent_task_id}
    parent_ids |= {row["parentTaskId"] for row in assignments.placements.values() if row.get("parentTaskId")}
    tasks = {task.pk: task for task in api._task_queryset().filter(
        pk__in=needed | day_ids | content_ids | parent_ids | set(assignments.placements), is_deleted=False)}
    workspace = api.get_or_create_workspace(request)
    from .personal_master_tree import visible_master_task_ids
    visible = visible_master_task_ids(user_id,
        [task for task in tasks.values() if api.can_view_task(request, task, workspace)], categories, assignments)
    if not daily:
        for index, pk in enumerate(sorted(needed | ((day_ids | parent_ids) & visible))):
            assignments.placements.setdefault(pk, {"parentTaskId": None, "categoryId": None, "sortOrder": 100000 + index})
    parent_map = todo_structure.projected_parents(categories, assignments, tasks, visible, day, user_id,
        full_tree=payload.get("fullTree") is True or payload.get("sourceDailyArrangement") is False)
    if daily and any(ref not in parent_map for ref in frontier):
        raise TaskDomainError("复制来源已变化，请重新复制", code="TODO_TIMELINE_CONFLICT", status=409)
    children = defaultdict(list)
    for node, parent in parent_map.items():
        if node[0] != "task" or not assignments.placements[node[1]].get("hidden"):
            children[parent].append(node)
    result, seen = [], set()
    full = payload.get("includeDescendants") is True or len(frontier) > 1
    while frontier:
        node = frontier.pop()
        if node in seen:
            continue
        seen.add(node)
        if len(seen) > 1000:
            raise TaskDomainError("一次最多复制 1000 个节点", code="TASK_NODE_COPY_LIMIT_EXCEEDED")
        row = by_id.get(node[1]) if node[0] == "category" else None
        if node[0] in {"task", "incoming"}:
            result.append(node[1])
        elif row and getattr(row, "display_type", "label") == "task" and row.content_task_id:
            result.append(row.content_task_id)
        if full:
            frontier.extend(children[node])
    return result


def prepare_copy_files(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        from . import task_views as api
        payload = api._body(request)
        timeline = view.__name__ == "todo_node_actions"
        independent = isinstance(payload, dict) and (payload.get("action") == "copy" if timeline
            else payload.get("mode") == "copy" and payload.get("copyBehavior") == "independent")
        if not independent:
            return view(request, *args, **kwargs)
        prepared = PreparedCopyFiles()
        try:
            api._org_snapshot(request, required=True)
            workspace = api.get_or_create_workspace(request)
            ids = _sources(api, request, payload, timeline)
            tasks = {task.pk: task for task in api._task_detail_queryset().filter(pk__in=set(ids))}
            for pk in ids:
                task = tasks.get(pk)
                if task is None or not api.can_view_task(request, task, workspace):
                    raise TaskDomainError("复制来源不存在或无权查看", code="TASK_NOT_FOUND", status=404)
                prepared.prepare(task)
            request._task_copy_files = prepared
            return view(request, *args, **kwargs)
        except TaskDomainError as exc:
            return api._domain_error(exc)
        except api.AuthOrgClientError as exc:
            return api._org_error(exc)
        finally:
            prepared.cleanup()
    return wrapped
