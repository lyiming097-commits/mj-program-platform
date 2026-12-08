"""Authorized, atomic cross-arrangement clipboard and calendar transfers."""
from django.db import transaction
from django.http import JsonResponse

from . import todo_timeline, todo_audit, daily_arrangements
from .models import TaskItem
from .task_permissions import TaskDomainError


def is_cross_arrangement(payload):
    target_daily = payload.get("dailyArrangement") is True
    source_daily = payload.get("sourceDailyArrangement", target_daily) is True
    return target_daily != source_daily or (target_daily and
        payload.get("sourceDate", payload.get("effectiveDate")) != payload.get("effectiveDate"))


def transfer_request(request, payload, *, action):
    from . import task_views as api
    from .personal_master_tree import visible_master_task_ids

    user_id = api.request_user_id(request)
    if not user_id:
        raise TaskDomainError("请先登录", code="USER_REQUIRED", status=401)
    target_day = todo_timeline.effective_date(payload.get("effectiveDate"))
    source_day = todo_timeline.effective_date(payload.get("sourceDate"))
    target_daily = payload.get("dailyArrangement") is True
    source_daily = payload.get("sourceDailyArrangement", target_daily) is True
    if action == "copy":
        todo_timeline.require_task_creation_date(target_day)
    if payload.get("placement", "inside") != "inside":
        raise TaskDomainError("跨日期请放入目标日期或节点下级", code="INVALID_TODO_PLACEMENT")

    def parse_ref(value, *, root=False):
        if not isinstance(value, dict):
            raise TaskDomainError("请选择时序节点", code="INVALID_TODO_NODE")
        if root and value.get("kind") == "day":
            return ("day", None)
        if value.get("kind") not in {"task", "category"}:
            raise TaskDomainError("请选择标签或任务", code="INVALID_TODO_NODE")
        pk = api._parse_optional_id(value.get("id"), field="时序节点ID")
        if not pk:
            raise TaskDomainError("请选择时序节点", code="INVALID_TODO_NODE")
        return value["kind"], pk

    raw_sources = payload.get("sources")
    if not isinstance(raw_sources, list) or not 1 <= len(raw_sources) <= 500:
        raise TaskDomainError("请选择要操作的节点", code="INVALID_TODO_NODE")
    sources = list(dict.fromkeys(parse_ref(row) for row in raw_sources))
    target = parse_ref(payload.get("target"), root=True)
    stored_files, copied_ids, committed = [], [], False
    workspace = api.get_or_create_workspace(request)
    try:
        with transaction.atomic():
            workspace = api.TaskWorkspace.objects.select_for_update().get(pk=workspace.pk)
            api._lock_todo_category_template(user_id, enable_daily=source_daily or target_daily)
            source_rows, source_state = todo_timeline.state_for_date(user_id, source_day, daily=source_daily)
            target_rows, target_state = todo_timeline.state_for_date(user_id, target_day, daily=target_daily)
            todo_timeline.check_revision(target_state, payload, required=True)
            todo_timeline.check_revision(source_state, payload.get("sourceRevision") or {}, required=True)
            parents = daily_arrangements.live_parents(source_rows, source_state)
            target_parents = daily_arrangements.live_parents(target_rows, target_state)
            if any(ref not in parents for ref in sources) or (target[0] != "day" and target not in target_parents):
                raise TaskDomainError("来源或目标位置已变化，请刷新后重试", code="TODO_TIMELINE_CONFLICT", status=409)
            fixed = {("category", row.pk) for row in source_rows if getattr(row, "default_role", "") == "memo"}
            if fixed.intersection(sources):
                raise TaskDomainError("备忘录是固定分支，只能整理其内容", code="PERSONAL_MEMO_FIXED")
            contents = daily_arrangements.content_map(source_rows, source_state)
            target_contents = daily_arrangements.content_map(target_rows, target_state)
            tasks = {task.pk: task for task in api._task_queryset().filter(
                pk__in=set(contents.values()) | set(target_contents.values()), is_deleted=False, is_task=True)}
            readable = [task for task in tasks.values() if api.can_view_task(request, task, workspace)]
            visible = visible_master_task_ids(user_id, readable, source_rows, source_state)
            target_visible = visible_master_task_ids(user_id, readable, target_rows, target_state)
            _, children = daily_arrangements.closure(parents, sources)
            # Only subtree content is transferred; ancestors are not copied by
            # manual arrangement (they are added by automatic rollover only).
            members, pending = set(), list(sources)
            include_descendants = action == "move" or len(sources) > 1 or payload.get("includeDescendants") is True
            while pending:
                ref = pending.pop()
                if ref in members:
                    continue
                members.add(ref)
                if include_descendants:
                    pending.extend(children.get(ref, ()))
            if len(members) > 1000:
                raise TaskDomainError("一次最多处理 1000 个节点", code="TODO_COPY_LIMIT_EXCEEDED")
            if any(contents.get(ref) and contents[ref] not in visible for ref in members) or (
                    target_contents.get(target) and target_contents[target] not in target_visible):
                raise TaskDomainError("任务不存在或无权查看", code="TASK_NOT_FOUND", status=404)
            if action == "reference" and not any(contents.get(ref) for ref in members):
                raise TaskDomainError("所选范围没有可引用的任务", code="REFERENCE_TASK_REQUIRED")
            # Selection parents cover their children once, even for mixed selection.
            roots = []
            for ref in sources:
                parent, seen = parents.get(ref), set()
                while parent in parents and parent not in sources and parent not in seen:
                    seen.add(parent)
                    parent = parents[parent]
                if parent not in sources:
                    roots.append(ref)
            before_source = todo_audit.snapshot(source_rows, source_state)
            before_target = todo_audit.snapshot(target_rows, target_state)

            def copy_task(task):
                pk = api._independent_task_copy(task, request, stored_files, personal_work_owner_id=user_id,
                    destination_scope="person")
                copied = TaskItem.objects.get(pk=pk)
                copied.origin_scope, copied.origin_department = "person", None
                copied.origin_user_id, copied.origin_user_name = user_id, api.request_user_name(request)
                copied.save(update_fields=["origin_scope", "origin_department", "origin_user_id", "origin_user_name"])
                copied_ids.append(pk)
                return pk

            # Arranging from the collection makes references; it must never
            # take a company/department original out of its source view.
            reference = action != "move" or not source_daily
            roots = daily_arrangements.transfer(user_id, source_rows, source_state, target_rows, target_state,
                roots, tasks, source_day=source_day, target_day=target_day, actor=api.request_actor_id(request),
                target=target, reference=reference, include_descendants=include_descendants,
                deduplicate=action == "move", copy_task=copy_task if action == "copy" else None)
            todo_audit.record(request, target_day, action, before_target, target_rows, target_state)
            version = todo_timeline.save_state(user_id, target_day, target_rows, target_state, api.request_actor_id(request))
            if not reference:
                todo_audit.record(request, source_day, "move", before_source, source_rows, source_state)
                source_version = todo_timeline.save_state(user_id, source_day, source_rows, source_state, api.request_actor_id(request))
                version["preservedVersions"] = [source_version]
            data = {"ok": True, "timelineVersion": api._todo_response_version(request, version),
                    "roots": [{"kind": kind, "id": str(pk)} for kind, pk in roots],
                    "tasks": [api._serialize_task(task, request, workspace, include_search_detail=True)
                              for task in api._task_queryset().filter(pk__in=copied_ids)]}
            if copied_ids:
                data["revision"] = api.bump_workspace_revision(workspace, actor_id=api.request_actor_id(request))
        committed = True
        return JsonResponse(data)
    finally:
        if not committed:
            for storage, name in stored_files:
                storage.delete(name)
