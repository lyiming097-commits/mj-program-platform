"""Reference branches between ordinary trees and private arrangements.

The source is read and version checked, never moved. Content permissions stay
with the task's source; only the destination positions and label containers are new.
"""
from types import SimpleNamespace

from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone

from . import daily_arrangements, todo_audit, todo_timeline
from .models import TaskTreeNode
from .task_permissions import TaskDomainError, task_assignee_matches_user


def _ref(api, value, *, root=False):
    if isinstance(value, dict):
        kind = value.get("kind")
        if root and kind == "day":
            return ("day", None)
        if kind in {"task", "category"}:
            pk = api._parse_optional_id(value.get("id"), field="节点ID")
            if pk:
                return (kind, pk)
    raise TaskDomainError("请选择有效的节点位置", code="INVALID_TODO_NODE")


def _timeline(api, request, spec):
    if not isinstance(spec, dict) or not isinstance(spec.get("dailyArrangement"), bool):
        raise TaskDomainError("缺少日期安排信息，请刷新后重试", code="INVALID_TODO_NODE")
    user_id = api.request_user_id(request)
    if spec.get("userId", user_id) != user_id:
        raise TaskDomainError("不能修改或引用代看的个人工作", code="PERSONAL_WORK_FORBIDDEN", status=403)
    day = todo_timeline.effective_date(spec.get("effectiveDate"))
    api._lock_todo_category_template(user_id, enable_daily=spec["dailyArrangement"])
    rows, state = todo_timeline.state_for_date(user_id, day, daily=spec["dailyArrangement"])
    todo_timeline.check_revision(state, spec, required=True)
    return day, rows, state


def _ordinary_members(api, request, workspace, payload):
    _, specs = api._batch_transfer_source_specs(payload)
    sources = []
    for spec in specs:
        if spec["kind"] == "task":
            row = api._task_node_by_id(spec["id"])
            api._lock_task_node_version({"nodeVersion": spec["nodeVersion"]}, row)
            namespace = api.task_node_tree_namespace(row)
            allowed = api.can_view_task_node(request, row, workspace)
        else:
            row = api._category_from_id(spec["id"], for_update=True)
            namespace = api.category_tree_namespace(row)
            allowed = api.can_view_category(request, row, workspace)
        if not allowed:
            raise TaskDomainError("无权引用来源节点", code="TASK_NODE_NOT_FOUND", status=404)
        if spec["sourceTreeKey"] != api._task_node_tree_key(namespace):
            raise TaskDomainError("来源位置已变化，请刷新后重试", code="BATCH_SOURCE_TREE_CONFLICT", status=409)
        sources.append({**spec, "row": row, "namespace": namespace})
    full = len(sources) > 1 or payload.get("includeDescendants") is True
    if full:
        sources = api._assert_batch_transfer_roots_disjoint(sources, collapse_nested=True)
    members = []
    for source in sources:
        kind = "node" if source["kind"] == "task" else "category"
        branch = api._locked_active_mixed_subtree(kind, source["row"]) if full else [(kind, source["row"], None)]
        for kind, row, parent in branch:
            if kind == "node":
                allowed = api.can_view_task_node(request, row, workspace)
                namespace = api.task_node_tree_namespace(row)
                title = row.task.content
                task_id = row.task_id if row.display_type == "task" and row.task.is_task else None
            else:
                allowed = api.can_view_category(request, row, workspace)
                namespace = api.category_tree_namespace(row)
                title, task_id = row.name, None
            if not allowed or namespace != source["namespace"]:
                raise TaskDomainError("来源分支存在无权查看的节点", code="TASK_NODE_SUBTREE_FORBIDDEN", status=403)
            members.append(((kind, row.pk), parent, title, task_id))
            if len(members) > 1000:
                raise TaskDomainError("一次最多引用 1000 个节点", code="TASK_NODE_COPY_LIMIT_EXCEEDED")
    return members


def _timeline_members(api, request, workspace, payload):
    _, rows, state = _timeline(api, request, payload["sourceTimeline"])
    parents = daily_arrangements.live_parents(rows, state)
    by_id = {row.pk: row for row in rows}
    sources = list(dict.fromkeys(_ref(api, row) for row in payload["sources"]))
    full = len(sources) > 1 or payload.get("includeDescendants") is True
    if any(ref not in parents for ref in sources):
        raise TaskDomainError("来源位置已变化，请刷新后重试", code="TODO_TIMELINE_CONFLICT", status=409)
    if any(ref[0] == "category" and getattr(by_id[ref[1]], "default_role", "") == "memo" for ref in sources):
        raise TaskDomainError("备忘录是固定分支，只能引用其内容", code="PERSONAL_MEMO_FIXED")
    content = daily_arrangements.content_map(rows, state)
    tasks = {task.pk: task for task in api._task_queryset().filter(pk__in=set(content.values()), is_deleted=False, is_task=True)}
    children = {}
    for ref, parent in parents.items():
        children.setdefault(parent, []).append(ref)
    def order(ref):
        return (by_id[ref[1]].sort_order if ref[0] == "category" else state.placements[ref[1]].get("sortOrder", 0), ref)
    for values in children.values():
        values.sort(key=order)
    roots = []
    for ref in sources:
        parent, seen = parents[ref], set()
        while parent in parents and parent not in sources and parent not in seen:
            seen.add(parent)
            parent = parents[parent]
        if parent not in sources:
            roots.append(ref)
    members = []
    def visit(ref, parent=None):
        task_id = content.get(ref)
        task = tasks.get(task_id)
        if task_id and (not task or not api.can_view_task(request, task, workspace)):
            raise TaskDomainError("来源分支存在无权查看的任务", code="TASK_NOT_FOUND", status=404)
        title = task.content if task else by_id[ref[1]].name
        members.append((ref, parent, title, task_id))
        if len(members) > 1000:
            raise TaskDomainError("一次最多引用 1000 个节点", code="TASK_NODE_COPY_LIMIT_EXCEEDED")
        for child in children.get(ref, ()) if full else ():
            visit(child, ref)
    for ref in roots:
        visit(ref)
    return members


def _inbox_members(api, request, workspace, payload):
    """Dynamic reminders have no stored source position; validate membership.

    Only the displayed task is referenced, never its unseen source-tree branch.
    The destination is a private daily arrangement and owns its own structure.
    """
    spec = payload["sourceInbox"]
    user_id = api.request_user_id(request)
    if not isinstance(spec, dict) or spec.get("userId", user_id) != user_id:
        raise TaskDomainError("不能引用代看的待办提醒", code="PERSONAL_WORK_FORBIDDEN", status=403)
    destination = payload.get("targetTimeline")
    if ("sourceTimeline" in payload or not isinstance(destination, dict)
            or destination.get("dailyArrangement") is not True):
        raise TaskDomainError("待办提醒只能拖入日期安排", code="INVALID_TODO_NODE")
    refs = [_ref(api, value) for value in payload["sources"]]
    if any(kind != "task" for kind, _ in refs):
        raise TaskDomainError("请选择待办提醒中的任务", code="INVALID_TODO_NODE")
    tasks = {task.pk: task for task in api._task_queryset().filter(
        pk__in=[pk for _, pk in refs], is_deleted=False, is_task=True)}
    members = []
    for value, ref in zip(payload["sources"], refs):
        task = tasks.get(ref[1])
        if (not task or not task_assignee_matches_user(task, user_id)
                or not api.can_view_task(request, task, workspace)):
            raise TaskDomainError("待办提醒已变化，请刷新后重试", code="DAILY_INCOMING_CONFLICT", status=409)
        assigned_at = next((row.created_at for row in task.assignees.all()
                            if row.user_id == user_id), task.created_at)
        day = todo_timeline.effective_date(value.get("effectiveDate"))
        if day != timezone.localtime(assigned_at).date() or day > timezone.localdate():
            raise TaskDomainError("分配日期已变化，请刷新后重试", code="DAILY_INCOMING_CONFLICT", status=409)
        members.append((ref, None, task.content, task.pk))
    # Multiple visual reminders of one task in a single drag are one source.
    return list(dict((ref, (ref, parent, title, task_id))
                     for ref, parent, title, task_id in members).values())


def _into_timeline(api, request, workspace, payload, members):
    day, rows, state = _timeline(api, request, payload["targetTimeline"])
    target = _ref(api, payload["targetTimeline"].get("target"), root=True)
    parents = daily_arrangements.live_parents(rows, state)
    if target[0] != "day" and target not in parents:
        raise TaskDomainError("目标位置已变化，请刷新后重试", code="TODO_TIMELINE_CONFLICT", status=409)
    target_task = daily_arrangements.content_map(rows, state).get(target)
    if target_task:
        task = api._task_queryset().filter(pk=target_task, is_deleted=False).first()
        if not task or not api.can_view_task(request, task, workspace):
            raise TaskDomainError("无权查看目标任务", code="TASK_NOT_FOUND", status=404)
    placement = api._move_placement(payload)
    if placement != "inside" and (target[0] == "day" or any(
            target == ("category", row.pk) and getattr(row, "default_role", "") == "memo" for row in rows)):
        raise TaskDomainError("固定节点不能参与排序", code="INVALID_TODO_PLACEMENT")
    before = todo_audit.snapshot(rows, state)
    mapping = {ref: index + 1 for index, (ref, _, _, _) in enumerate(members)}
    source_rows = [SimpleNamespace(pk=mapping[ref], name=title, sort_order=index,
        parent_id=mapping.get(parent), parent_task_id=None, parent_other=False,
        content_task_id=task_id, display_type="task" if task_id else "label",
        start_date=None if task_id else day, is_original=False)
        for index, (ref, parent, title, task_id) in enumerate(members)]
    source_state = todo_timeline.TimelineAssignments()
    task_ids = {task_id for _, _, _, task_id in members if task_id}
    tasks = {task.pk: task for task in api._task_queryset().filter(pk__in=task_ids)}
    roots = daily_arrangements.transfer(api.request_user_id(request), source_rows, source_state,
        rows, state, [("category", mapping[ref]) for ref, parent, _, _ in members if parent not in mapping],
        tasks, source_day=day, target_day=day, actor=api.request_actor_id(request),
        target=target if placement == "inside" else ("day", None), reference=True, deduplicate=False)
    if placement != "inside":
        todo_timeline.move_nodes(rows, state, roots, target, placement)
    todo_audit.record(request, day, "reference", before, rows, state)
    version = todo_timeline.save_state(api.request_user_id(request), day, rows, state, api.request_actor_id(request))
    return {"timelineVersion": api._todo_response_version(request, version),
            "roots": [{"kind": kind, "id": str(pk)} for kind, pk in roots]}


def _into_tree(api, request, workspace, payload, members):
    if not isinstance(payload.get("destinationNodeVersions"), dict) or len(payload["destinationNodeVersions"]) > 2:
        raise TaskDomainError("缺少有效的目标位置版本，请刷新后重试", code="INVALID_TRANSFER_VERSIONS")
    placement = api._move_placement(payload)
    namespace, parent, category, anchor_kind, anchor_id = api._resolve_task_node_destination(
        payload, request, workspace, placement=placement,
        fallback_namespace=("person", None, api.request_user_id(request), None))
    api._require_selectable_department_namespace(namespace)
    api._lock_transfer_destination(payload, parent_node=parent, category=category,
                                   anchor_kind=anchor_kind, anchor_id=anchor_id)
    if not api.can_create_task_node(request, namespace=namespace, parent_node=parent, category=category, workspace=workspace):
        raise TaskDomainError("没有在目标位置新增引用的权限", code="TASK_NODE_CREATE_FORBIDDEN", status=403)
    container = api._task_node_destination_container(namespace, parent_node=parent, category=category)
    actor = api.request_actor_id(request)
    mapped, roots = {}, []
    for index, (ref, parent_ref, title, task_id) in enumerate(members):
        content = task_id or api._new_label_content(title, namespace, actor).pk
        row = TaskTreeNode.objects.create(task_id=content, display_type="task" if task_id else "label",
            parent_node=mapped.get(parent_ref, parent), category=category,
            tree_scope=namespace[0], tree_department_id=namespace[1], tree_user_id=namespace[2], tree_view_id=namespace[3],
            sort_order=index, created_by=actor, updated_by=actor)
        mapped[ref] = row
        if parent_ref not in mapped:
            roots.append(row)
    for row in roots:
        api.validate_task_node_parent(row, parent, category=category, destination_namespace=namespace)
    api._place_task_node_members(members=[("node", row, None) for row in roots], destination_container=container,
        placement=placement, anchor_kind=anchor_kind, anchor_id=anchor_id, actor_id=actor)
    changes = api._apply_department_layout_positions(request, workspace, payload.get("departmentPositions", []))
    api.record_history(request, target_type=api.TaskHistoryLog.TARGET_TASK, target_id=roots[0].task_id,
        target_name=roots[0].task.content, node_id=roots[0].pk, action="nodes_cross_view_referenced",
        action_label="跨视图引用", summary=f"跨视图引用 {len(roots)} 个分支",
        details={"sourceTimeline": payload.get("sourceTimeline"), "sourceDepartmentInbox": payload.get("sourceDepartmentInbox"),
                 "createdNodeIds": [str(row.pk) for row in mapped.values()],
                 "departmentLayoutChanges": changes})
    return {"roots": [{"kind": "task", "id": str(row.pk)} for row in roots]}


def transfer_request(request, payload):
    from . import task_views as api
    if payload.get("mode") != "copy" or payload.get("copyBehavior") != "reference":
        raise TaskDomainError("跨视图拖动只创建引用", code="INVALID_COPY_BEHAVIOR")
    if not api.request_user_id(request):
        raise TaskDomainError("请先登录", code="USER_REQUIRED", status=401)
    sources = payload.get("sources")
    if not isinstance(sources, list) or not 1 <= len(sources) <= 100:
        raise TaskDomainError("请选择 1～100 个来源节点", code="INVALID_BATCH_SOURCES")
    workspace = api.get_or_create_workspace(request)
    api._lock_revision(payload, workspace)
    _, _, org_revision = api._preflight_directory_mutation(request, payload)
    with transaction.atomic():
        workspace = api.TaskWorkspace.objects.select_for_update().get(pk=workspace.pk)
        api._lock_revision(payload, workspace)
        _, _, org_revision = api._refresh_directory_mutation(request, payload, org_revision)
        from .department_work import inbox_members as department_inbox_members
        source_reader = (department_inbox_members if "sourceDepartmentInbox" in payload else _inbox_members if "sourceInbox" in payload else
                         _timeline_members if "sourceTimeline" in payload else _ordinary_members)
        members = source_reader(api, request, workspace, payload)
        if not members:
            raise TaskDomainError("来源位置已变化，请刷新后重试", code="TODO_TIMELINE_CONFLICT", status=409)
        result = (_into_timeline if "targetTimeline" in payload else _into_tree)(api, request, workspace, payload, members)
        revision = api.bump_workspace_revision(workspace, actor_id=api.request_actor_id(request))
    return JsonResponse({"ok": True, "mode": "copy", "copyBehavior": "reference", **result,
                         "revision": revision, "orgRevision": org_revision})
