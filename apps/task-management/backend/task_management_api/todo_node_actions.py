"""Clipboard and type changes for positions in the shared personal tree.

Stable position identities preserve hierarchy across dates and type changes.
contentTaskId links task data; independent labels own a single active date.
Older task-id placements remain readable and movable.
"""

from collections import defaultdict
from types import SimpleNamespace

from django.db import transaction
from .task_conversion_versions import conversion_versions, check_conversion_versions
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from . import todo_timeline, todo_structure, todo_audit
from .models import TaskItem, TaskTodoCategory
from .task_permissions import TaskDomainError
from .task_identity import bind_todo_original, is_original_todo_position
from .task_copy_files import prepare_copy_files
from .label_lifecycle import retire_unplaced_labels


@csrf_exempt
@require_http_methods(["POST"])
@prepare_copy_files
def todo_node_actions(request):
    from . import task_views as api

    stored_files = []
    committed = False
    try:
        user_id = api.request_user_id(request)
        if not user_id:
            raise TaskDomainError("请先登录", code="USER_REQUIRED", status=401)
        payload = api._body(request)
        if not isinstance(payload, dict):
            raise TaskDomainError("请求 JSON 格式错误", code="INVALID_JSON")
        day = todo_timeline.effective_date(payload.get("effectiveDate"))
        if "sourceDate" in payload:
            todo_timeline.effective_date(payload["sourceDate"])
        action = payload.get("action")
        if not isinstance(action, str):
            raise TaskDomainError("无效的节点操作", code="INVALID_TODO_ACTION")
        from .daily_node_transfer import is_cross_arrangement, transfer_request
        if action in {"copy", "reference"} and is_cross_arrangement(payload):
            return transfer_request(request, payload, action=action)
        if action not in {"copy", "reference", "convert", "remove", "delete", "delete-selection", "group"}:
            raise TaskDomainError("无效的节点操作", code="INVALID_TODO_ACTION")
        group_display_type = payload.get("displayType", "label") if action == "group" else "label"
        if group_display_type not in ("label", "task"):
            raise TaskDomainError("无效的父节点类型", code="INVALID_NODE_DISPLAY_TYPE")
        group_task = action == "group" and group_display_type == "task"
        if group_task:
            todo_timeline.require_task_creation_date(day)

        def reference(value, *, target=False):
            if not isinstance(value, dict):
                raise TaskDomainError("请选择日期中的标签或任务", code="INVALID_TODO_NODE")
            kind = value.get("kind")
            if not isinstance(kind, str):
                raise TaskDomainError("请选择日期中的标签或任务", code="INVALID_TODO_NODE")
            if target and kind == "day":
                return ("day", None)
            if kind not in {"category", "task"}:
                raise TaskDomainError("固定日期和交办分组不能修改", code="INVALID_TODO_NODE")
            node_id = api._parse_optional_id(value.get("id"), field="时序节点ID")
            if not node_id:
                raise TaskDomainError("无效的时序节点", code="INVALID_TODO_NODE")
            if kind == "task" and value.get("incomingEntry") is True:
                if target or action not in {"copy", "reference"}:
                    raise TaskDomainError("自动交办入口不能修改", code="TODO_TIMELINE_FIXED_ENTRY", status=409)
                return ("incoming", node_id)
            return (kind, node_id)

        raw_sources = payload.get("sources")
        if not isinstance(raw_sources, list) or not 1 <= len(raw_sources) <= 100:
            raise TaskDomainError("请选择要操作的节点", code="INVALID_TODO_NODE")
        sources = list(dict.fromkeys(reference(item) for item in raw_sources))
        target = reference(payload.get("target"), target=True) if action in {"copy", "reference"} else None
        day_ids = payload.get("dayTaskIds", [])
        if not isinstance(day_ids, list) or len(day_ids) > 5000:
            raise TaskDomainError("无效的时序任务列表", code="INVALID_TODO_NODE")
        day_ids = {api._parse_optional_id(value, field="时序任务ID") for value in day_ids}
        if None in day_ids:
            raise TaskDomainError("无效的时序任务列表", code="INVALID_TODO_NODE")
        workspace = api.get_or_create_workspace(request)
        actor_id = api.request_actor_id(request)
        org_revision = None
        shared_mutation = action in {"delete-selection", "convert"} or group_task
        versions = conversion_versions(payload) if action == "convert" else None
        if shared_mutation:
            api._lock_revision(payload, workspace, task_content_only=versions is not None)
            _, _, org_revision = api._preflight_directory_mutation(request, payload)
        with transaction.atomic():
            workspace = api.TaskWorkspace.objects.select_for_update().get(pk=workspace.pk)
            if shared_mutation:
                api._lock_revision(payload, workspace, task_content_only=versions is not None)
                _, _, org_revision = api._refresh_directory_mutation(request, payload, org_revision)
            api._lock_todo_category_template(user_id, enable_daily=payload.get("dailyArrangement") is True)
            categories, assignments = todo_timeline.state_for_date(user_id, day, daily=payload.get("dailyArrangement") is True)
            todo_timeline.check_revision(assignments, payload, required=True)
            before = todo_audit.snapshot(categories, assignments)
            by_id = {row.pk: row for row in categories}
            if any(kind == 'category' and getattr(by_id.get(pk), 'default_role', '') == 'memo'
                   for kind, pk in sources):
                raise TaskDomainError('备忘录是固定分支，只能整理其内容', code='PERSONAL_MEMO_FIXED')
            refs = sources + ([target] if target else [])
            for kind, node_id in refs:
                if kind == "category" and node_id not in by_id:
                    raise TaskDomainError("时间图标签不存在或已删除", code="TODO_CATEGORY_NOT_FOUND", status=404)
            if action == "delete" and any(kind != "category" or getattr(by_id[pk], "display_type", "label") == "task" for kind, pk in sources):
                raise TaskDomainError("此操作只删除标签；任务请选择移除节点或删除任务", code="INVALID_TODO_ACTION")
            if action == "remove" and any(kind == "category" and getattr(by_id[pk], "display_type", "label") != "task" for kind, pk in sources):
                raise TaskDomainError("标签请使用删除", code="INVALID_TODO_ACTION")
            needed = {node_id for kind, node_id in refs if kind in {"task", "incoming"}}
            content_ids = {row.content_task_id for row in categories if getattr(row, "content_task_id", None)}
            parent_ids = {row.parent_task_id for row in categories if row.parent_task_id}
            parent_ids |= {row["parentTaskId"] for row in assignments.placements.values() if row.get("parentTaskId")}
            tasks = {task.pk: task for task in api._task_queryset().filter(
                pk__in=needed | day_ids | content_ids | parent_ids | set(assignments.placements), is_deleted=False,
            )}
            from .personal_master_tree import visible_master_task_ids
            visible = visible_master_task_ids(user_id,
                [task for task in tasks.values() if api.can_view_task(request, task, workspace)],
                categories, assignments)
            # Only an existing position in the current user's locked private
            # state may be removed after source access expires. Do not include
            # these IDs in content visibility or other structural actions.
            removable_external_refs = set()
            if action == "remove":
                for kind, node_id in sources:
                    row = by_id.get(node_id) if kind == "category" else None
                    task_id = getattr(row, "content_task_id", None) if row else node_id
                    task = tasks.get(task_id)
                    saved = (row is not None and getattr(row, "display_type", "label") == "task"
                             if kind == "category" else kind == "task" and node_id in assignments.placements
                             and not assignments.placements[node_id].get("hidden"))
                    if (saved and task is not None and task.record_origin == "external"
                            and not is_original_todo_position(task, user_id, kind, node_id,
                                categories=categories, assignments=assignments)):
                        removable_external_refs.add((kind, node_id))
            removable_external_ids = {pk for kind, pk in removable_external_refs if kind == "task"}
            if not needed.issubset(visible | removable_external_ids):
                raise TaskDomainError("任务不存在或不属于个人工作", code="TASK_NOT_FOUND", status=404)
            if assignments.daily:
                if any(kind in {"task", "incoming"} and (pk not in assignments.placements
                        or assignments.placements[pk].get("hidden")) for kind, pk in refs):
                    raise TaskDomainError("该日期的位置已变化，请刷新后重试", code="TODO_TIMELINE_CONFLICT", status=409)
            else:
                for index, pk in enumerate(sorted(needed | ((day_ids | parent_ids) & visible))):
                    assignments.placements.setdefault(pk, {"parentTaskId": None, "categoryId": None, "sortOrder": 100000 + index})
            parent_map = todo_timeline.parents(categories, assignments)
            if action in {"copy", "reference", "group", "convert"}:
                parent_map = todo_structure.projected_parents(categories, assignments, tasks, visible, day, user_id,
                    full_tree=payload.get("fullTree") is True)
                if any(ref not in parent_map for ref in refs if ref[0] != "day"):
                    raise TaskDomainError("该日期的来源或目标位置已变化，请刷新后重试", code="TODO_TIMELINE_CONFLICT", status=409)
            children = defaultdict(list)
            for node, parent in parent_map.items():
                if (node[0] == "task" and assignments.placements[node[1]].get("hidden")
                        and action not in {"remove", "delete", "delete-selection"}):
                    continue
                children[parent].append(node)

            def order(ref):
                return (by_id[ref[1]].sort_order if ref[0] == "category"
                        else assignments.placements.get(ref[1], {}).get("sortOrder", 0), ref)

            for nodes in children.values():
                nodes.sort(key=order)
            # Selection roots preserve their own subtrees exactly once.
            selected = set(sources)
            roots = []
            for source in sources:
                parent = parent_map.get(source)
                seen = set()
                while parent and parent not in selected and parent not in seen:
                    seen.add(parent)
                    parent = parent_map.get(parent)
                if parent not in selected:
                    roots.append(source)
            full = action in {"copy", "reference"} and (payload.get("includeDescendants") is True or len(sources) > 1)
            members = []

            def visit(ref, parent=None):
                members.append((ref, parent))
                if len(members) > 1000:
                    raise TaskDomainError("一次最多处理 1000 个节点", code="TODO_COPY_LIMIT_EXCEEDED")
                if full:
                    for child in children[ref]:
                        visit(child, ref)

            for root in roots:
                visit(root)

            def content(ref):
                return ref[1] if ref[0] in {"task", "incoming"} else getattr(by_id[ref[1]], "content_task_id", None)

            if action == "delete-selection":
                projected = todo_structure.projected_parents(categories, assignments, tasks, visible, day, user_id,
                    full_tree=payload.get("fullTree") is True)
                if any(ref not in projected for ref in sources):
                    raise TaskDomainError("选中位置已变化，请刷新后重试", code="TODO_TIMELINE_CONFLICT", status=409)

            for ref in [node for node, _parent in members] + ([target] if target else []):
                pk = content(ref) if ref[0] in {"task", "incoming", "category"} else None
                # Labels in this user's own saved structure are removable even
                # though plain content is excluded from task visibility seeds.
                if (action in {"delete", "delete-selection"} and ref[0] == "category"
                        and getattr(by_id[ref[1]], "display_type", "label") == "label"
                        and pk in tasks and not tasks[pk].is_task):
                    continue
                if pk and pk not in visible and ref not in removable_external_refs:
                    raise TaskDomainError("任务不存在或不属于个人工作", code="TASK_NOT_FOUND", status=404)

            def make_node(name, parent, task_id=None, display_type="label"):
                identity = TaskTodoCategory.objects.create(owner_user_id=user_id, name=name,
                    created_by=actor_id, updated_by=actor_id)
                sibling_refs = [ref for ref, current_parent in todo_timeline.parents(categories, assignments).items()
                                if current_parent == parent]
                sort_order = max((order(ref)[0] for ref in sibling_refs), default=-1) + 1
                row = SimpleNamespace(pk=identity.pk, name=name, sort_order=sort_order,
                    parent_id=None, parent_task_id=None, parent_other=False,
                    content_task_id=task_id, display_type=display_type,
                    start_date=day if display_type == "label" else None)
                categories.append(row)
                by_id[row.pk] = row
                todo_timeline.set_parent(by_id, assignments, ("category", row.pk), parent)
                return row

            result_roots = []
            changed_tasks = set()
            deleted_tasks = {}
            converted_originals = {}
            conversion_visible = set(parent_map)
            if action == "group":
                name = api.normalize_content(payload.get("name"))
                parents = {parent_map.get(ref) for ref in sources}
                if len(parents) != 1 or None in parents or any(ref[0] == "incoming" for ref in sources):
                    raise TaskDomainError("新建父节点只能整理同一父级下的节点", code="GROUP_SIBLINGS_REQUIRED")
                parent = next(iter(parents))
                if parent[0] in {"other", "incoming"}:
                    raise TaskDomainError("他人交办分组由系统生成，不能新建父节点", code="TODO_TIMELINE_FIXED_ENTRY")
                siblings = list(children[parent])
                row = make_node(name, parent)
                if group_task:
                    task = TaskItem.objects.create(content=name, is_task=True,
                        origin_scope="person", origin_user_id=user_id, personal_work_owner_id=user_id,
                        origin_user_name=api.request_user_name(request), created_by_user_id=user_id,
                        created_by_name=api.request_user_name(request), actor_user_id=actor_id,
                        assignee_user_id=user_id, assignee_user_name=api.request_user_name(request),
                        start_date=day, estimated_completion_date=None, completion_confirmation_required=False)
                    api._replace_task_assignees(task, [{"id": user_id, "name": api.request_user_name(request)}], request=request, newly_created=True)
                    api._create_task_process_record(task, request, action=api.TaskProcessRecord.ACTION_CREATED,
                        from_stage=task.workflow_stage, to_stage=task.workflow_stage)
                    bind_todo_original(task.pk, user_id, row.pk)
                    row.content_task_id = task.pk
                    row.display_type = "task"
                    row.start_date = None
                    row.is_original = True
                    assignments.placements[task.pk] = {"hidden": True, "sortOrder": 0}
                    changed_tasks.add(task.pk)
                new_ref = ("category", row.pk)
                for index, ref in enumerate(sorted(sources, key=order)):
                    todo_timeline.set_parent(by_id, assignments, ref, new_ref)
                    if ref[0] == "category":
                        by_id[ref[1]].sort_order = index
                    else:
                        assignments.placements[ref[1]]["sortOrder"] = index
                grouped, inserted = [], False
                for ref in siblings:
                    if ref in selected:
                        if not inserted:
                            grouped.append(new_ref)
                            inserted = True
                    else:
                        grouped.append(ref)
                for index, ref in enumerate(grouped):
                    if ref[0] == "category":
                        by_id[ref[1]].sort_order = index
                    else:
                        assignments.placements[ref[1]]["sortOrder"] = index
                result_roots.append({"kind": "category", "id": str(row.pk)})
            elif action in {"copy", "reference"}:
                copied = {}
                reference_count = 0
                for ref, parent in members:
                    source = by_id[ref[1]] if ref[0] == "category" else None
                    pk = content(ref)
                    is_task = ref[0] in {"task", "incoming"} or getattr(source, "display_type", "label") == "task"
                    if source and getattr(source, "label_before_start", False) and pk and tasks[pk].start_date and day < tasks[pk].start_date:
                        is_task = False
                    name = tasks[pk].content if pk else source.name
                    copied_task_id = None
                    if is_task:
                        if action == "reference":
                            copied_task_id = pk
                            reference_count += 1
                        else:
                            todo_timeline.require_task_creation_date(day)
                            copied_task_id = api._independent_task_copy(tasks[pk], request, stored_files,
                                personal_work_owner_id=user_id, destination_scope="person")
                            # Private copies are the user's own work, not a new
                            # assignment from the original source department.
                            copied_task = TaskItem.objects.get(pk=copied_task_id)
                            copied_task.origin_scope = "person"
                            copied_task.origin_department = None
                            copied_task.origin_user_id = user_id
                            copied_task.origin_user_name = api.request_user_name(request)
                            copied_task.save(update_fields=["origin_scope", "origin_department", "origin_user_id",
                                                           "origin_user_name"])
                            changed_tasks.add(copied_task_id)
                            assignments.placements[copied_task_id] = {"hidden": True, "sortOrder": 0}
                    destination = ("category", copied[parent].pk) if parent else target
                    row = make_node(name, destination, copied_task_id, "task" if is_task else "label")
                    if copied_task_id and action == "copy":
                        bind_todo_original(copied_task_id, user_id, row.pk)
                    if copied_task_id:
                        row.is_original = action == "copy"
                    copied[ref] = row
                    if not parent:
                        result_roots.append({"kind": "category", "id": str(row.pk)})
                if action == "reference" and not reference_count:
                    raise TaskDomainError("所选范围没有可引用的任务", code="REFERENCE_TASK_REQUIRED")
            elif action == "convert":
                display_type = payload.get("displayType")
                if display_type not in {"task", "label"}:
                    raise TaskDomainError("节点形态无效", code="INVALID_NODE_DISPLAY_TYPE")
                selected_content = {content(source) for source in sources if content(source)}
                if not selected_content.issubset(visible):
                    raise TaskDomainError("任务不存在或不属于个人工作", code="TASK_NOT_FOUND", status=404)
                check_conversion_versions(versions, [tasks[pk] for pk in selected_content])
                conversions = []
                for source in sources:
                    pk = content(source)
                    current_type = "task" if source[0] == "task" else getattr(by_id[source[1]], "display_type", "label")
                    if current_type == display_type:
                        result_roots.append({"kind": source[0], "id": str(source[1])})
                        continue
                    if pk and not api.can_edit_task(request, tasks[pk], workspace):
                        raise TaskDomainError("没有修改任务的权限", code="TASK_FORBIDDEN", status=403)
                    if display_type == "task":
                        todo_timeline.require_task_creation_date(day)
                    conversions.append(source)
                for source in conversions:
                    pk = content(source)
                    primary = pk and is_original_todo_position(tasks[pk], user_id, *source,
                        categories=categories, assignments=assignments)
                    if source[0] == "category":
                        row = by_id[source[1]]
                    else:
                        row = make_node(tasks[pk].content, parent_map[source], pk)
                        row.is_original = primary
                        row.sort_order = assignments.placements[pk].get("sortOrder", 0)
                        new_ref = ("category", row.pk)
                        # Keep selected parent/child chains intact regardless
                        # of selection order as task placements become labels.
                        for child, parent in list(parent_map.items()):
                            if parent == source:
                                todo_timeline.set_parent(by_id, assignments, child, new_ref)
                                parent_map[child] = new_ref
                        parent_map[new_ref] = parent_map.pop(source)
                        if source in conversion_visible:
                            conversion_visible.add(new_ref)
                        assignments.placements[pk]["hidden"] = True
                    if display_type == "label":
                        if primary:
                            converted_originals[pk] = tasks[pk]
                        else:
                            from .task_label_conversion import detach_category
                            detach_category(row, tasks[pk].content, day=day)
                    elif pk:
                        # Old label-shaped task occurrences also become a new
                        # independent task; never restore the previous link.
                        if primary:
                            converted_originals[pk] = tasks[pk]
                        row.name = tasks[pk].content
                        row.content_task_id = None
                        pk = None
                    if display_type == "task" and not pk:
                        task = TaskItem.objects.create(content=row.name, origin_scope="person", origin_user_id=user_id,
                            personal_work_owner_id=user_id,
                            origin_user_name=api.request_user_name(request), created_by_user_id=user_id,
                            created_by_name=api.request_user_name(request), actor_user_id=actor_id,
                            assignee_user_id=user_id, assignee_user_name=api.request_user_name(request), start_date=day,
                            estimated_completion_date=None,
                            completion_confirmation_required=False)
                        pk = task.pk
                        api._replace_task_assignees(task, [{"id": user_id, "name": api.request_user_name(request)}], request=request, newly_created=True)
                        api._create_task_process_record(task, request,
                            action=api.TaskProcessRecord.ACTION_CREATED,
                            from_stage=task.workflow_stage, to_stage=task.workflow_stage)
                        bind_todo_original(pk, user_id, row.pk)
                        row.content_task_id = pk
                        row.start_date = None
                        row.is_original = True
                        row.label_before_start = False
                        row.rolled_from_date = None
                        row.keep_visible = None
                        row.keep_subtree = False
                        changed_tasks.add(pk)
                        assignments.placements[pk] = {"hidden": True, "sortOrder": 0}
                        api.record_history(request, target_type=api.TaskHistoryLog.TARGET_TASK, target_id=pk,
                            target_name=task.content, action="created", action_label="创建任务",
                            summary="从日期标签转为任务", details={"effectiveDate": day.isoformat()})
                    row.display_type = display_type
                    result_roots.append({"kind": "category", "id": str(row.pk),
                        "sourceKind": source[0], "sourceId": str(source[1])})
            else:
                # Removing a reference is allowed even when it is the last
                # local reference. The stable original is protected instead.
                for ref in sources:
                    pk = content(ref)
                    if action in {"remove", "delete-selection"} and ref[0] == "task" and assignments.placements.get(pk, {}).get("hidden"):
                        raise TaskDomainError("自动交办入口不能移除，请选择日志里的引用位置",
                            code="TODO_TIMELINE_FIXED_ENTRY", status=409)
                    if action == "remove" and pk and is_original_todo_position(tasks[pk], user_id, *ref,
                            categories=categories, assignments=assignments):
                        raise TaskDomainError("任务本体不能移除引用，请选择删除任务",
                            code="TASK_ORIGINAL_REMOVE_FORBIDDEN", status=409)
                    is_task = ref[0] == "task" or getattr(by_id[ref[1]], "display_type", "label") == "task"
                    if ref[0] == "category" and getattr(by_id[ref[1]], "label_before_start", False) and pk and tasks[pk].start_date and day < tasks[pk].start_date:
                        is_task = False
                    if action == "delete-selection" and is_task and pk and is_original_todo_position(tasks[pk], user_id, *ref,
                            categories=categories, assignments=assignments):
                        task = api._task_by_id(pk)
                        if not api.can_delete_task(request, task, workspace):
                            raise TaskDomainError("没有删除全部选中任务的权限", code="TASK_DELETE_FORBIDDEN", status=403)
                        raw = next(row for row in raw_sources if reference(row) == ref)
                        api._lock_task_version({"version": raw.get("taskVersion")}, task)
                        deleted_tasks[pk] = task
                if deleted_tasks:
                    # Include other local occurrences of deleted originals when
                    # promoting children, so no surviving branch points at them.
                    sources = list(dict.fromkeys([*sources, *[ref for ref in parent_map
                        if ref[0] in {"task", "category"} and content(ref) in deleted_tasks]]))
                    selected = set(sources)
                # Remove selected occurrences; lift remaining children, never
                # delete shared content or positions in ordinary trees.
                def hide_position(task_id):
                    # Suppression markers are not positions. Drop their old
                    # parents before validation, including same-batch deletions.
                    assignments.placements[task_id] = {"hidden": True,
                        "sortOrder": assignments.placements[task_id].get("sortOrder", 0)}
                    assignments.pop(task_id, None)

                for source in sources:
                    destination = parent_map.get(source, ("day", None))
                    seen = set()
                    while destination in selected:
                        if destination in seen:
                            raise TaskDomainError("节点层级存在循环", code="TASK_NODE_CYCLE")
                        seen.add(destination)
                        destination = parent_map.get(destination, ("day", None))
                    for child in children[source]:
                        if child not in selected:
                            if child[0] == "task" and assignments.placements[child[1]].get("hidden"):
                                hide_position(child[1])
                            else:
                                todo_timeline.set_parent(by_id, assignments, child, destination)
                    if source[0] == "category":
                        categories = [row for row in categories if row.pk != source[1]]
                    else:
                        hide_position(source[1])
            from .personal_master_tree import reconcile_state
            if not assignments.daily:
                reconcile_state(user_id, [task for pk, task in tasks.items()
                    if pk in visible and pk not in converted_originals and pk not in deleted_tasks], categories, assignments)
            todo_timeline.validate_structure(categories, assignments)
            todo_audit.record(request, day, "group-task" if group_task else action, before, categories, assignments)
            version = todo_timeline.save_state(user_id, day, categories, assignments, actor_id)
            removed_content_ids = content_ids - {getattr(row, "content_task_id", None) for row in categories}
            deleted_labels = retire_unplaced_labels(request, removed_content_ids) if action in {
                "remove", "delete", "delete-selection"} else []
            if converted_originals:
                from .task_label_conversion import demote_tasks
                from .models import TaskTodoTimelineVersion
                demote_tasks(request, converted_originals.values(), workspace,
                    visible_overrides={(user_id, day): conversion_visible}, effective_day=day)
                persisted = todo_timeline.active_versions(user_id).get(
                    effective_date=todo_timeline.structure_date(day, daily=assignments.daily))
                version = todo_timeline.version_payload(persisted)
                version["preservedVersions"] = [todo_timeline.version_payload(row)
                    for row in todo_timeline.active_versions(user_id).exclude(pk=persisted.pk)]
                categories, assignments = todo_timeline.state_for_date(user_id, day, daily=assignments.daily)
                visible.difference_update(converted_originals)
            if deleted_tasks:
                from .node_selection_delete import delete_contents
                from .models import TaskTodoTimelineVersion
                for task in deleted_tasks.values():
                    api._soft_delete_task_tree_nodes(task, actor_id=actor_id)
                delete_contents(request, deleted_tasks.values())
                persisted = todo_timeline.active_versions(user_id).get(
                    effective_date=todo_timeline.structure_date(day, daily=assignments.daily))
                version = {**todo_timeline.version_payload(persisted), "preservedVersions": version.get("preservedVersions", [])}
                categories, assignments = todo_timeline.state_for_date(user_id, day, daily=assignments.daily)
                visible.difference_update(deleted_tasks)
            visible.update(changed_tasks)
            version = api._todo_response_version(request, version)
            changes = [todo_timeline.placement_payload(pk, {**placement,
                "parentTaskId": placement.get("parentTaskId") if placement.get("parentTaskId") in visible else None})
                for pk, placement in assignments.placements.items() if pk in visible]
            data = {"ok": True, "timelineVersion": version, "placementChanges": changes, "roots": result_roots,
                    "staleDayTaskIds": [str(pk) for pk in sorted(day_ids - visible)],
                    "tasks": [api._serialize_task(task, request, workspace, include_search_detail=True)
                              for task in api._task_queryset().filter(pk__in=changed_tasks)]}
            if action == "delete-selection":
                data["deletedTaskIds"] = [str(pk) for pk in deleted_tasks]
            if deleted_labels:
                data.setdefault("deletedTaskIds", []).extend(row["id"] for row in deleted_labels)
            if shared_mutation:
                data["orgRevision"] = org_revision
            if converted_originals:
                data["deletedTaskIds"] = [str(pk) for pk in converted_originals]
                data["reloadWorkspace"] = True
            if changed_tasks or converted_originals or deleted_labels or action == "delete-selection":
                data["revision"] = api.bump_workspace_revision(workspace, actor_id=actor_id)
        committed = True
        return JsonResponse(data)
    except TaskDomainError as exc:
        return api._domain_error(exc)
    except api.AuthOrgClientError as exc:
        return api._org_error(exc)
    finally:
        if not committed:
            for storage, name in stored_files:
                storage.delete(name)
