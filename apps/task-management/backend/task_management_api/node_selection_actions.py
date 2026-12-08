"""Atomic content edits and grouping for explicitly selected mind-map nodes."""

from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from .models import TaskItem, TaskTreeNode, TaskWorkspace, TaskHistoryLog
from .task_permissions import TaskDomainError
from .task_conversion_versions import conversion_versions, check_conversion_versions


@csrf_exempt
@require_http_methods(["POST"])
def convert_selected_nodes(request):
    from . import task_views as api
    try:
        payload = api._body(request)
        if not isinstance(payload, dict):
            raise TaskDomainError("请求 JSON 格式错误", code="INVALID_JSON")
        display_type = payload.get("displayType")
        if display_type not in {TaskTreeNode.DISPLAY_TASK, TaskTreeNode.DISPLAY_LABEL}:
            raise TaskDomainError("节点形态无效", code="INVALID_NODE_DISPLAY_TYPE")
        _, specs = api._batch_transfer_source_specs({**payload, "mode": "move"})
        if any(spec["kind"] != "task" for spec in specs):
            raise TaskDomainError("请选择任务或标签", code="INVALID_BATCH_SOURCES")
        versions = conversion_versions(payload)
        workspace = api.get_or_create_workspace(request)
        api._lock_revision(payload, workspace, task_content_only=versions is not None)
        _, _, org_revision = api._preflight_directory_mutation(request, payload)
        with transaction.atomic():
            workspace = TaskWorkspace.objects.select_for_update().get(pk=workspace.pk)
            api._lock_revision(payload, workspace, task_content_only=versions is not None)
            _, employees, org_revision = api._refresh_directory_mutation(request, payload, org_revision)
            nodes, contents = [], {}
            for spec in specs:
                node = api._task_node_by_id(spec["id"])
                api._lock_task_node_version({"nodeVersion": spec["nodeVersion"]}, node)
                if not api.can_view_task_node(request, node, workspace):
                    raise TaskDomainError("选中节点不存在或无权查看", code="TASK_NODE_NOT_FOUND", status=404)
                if spec["sourceTreeKey"] != api._task_node_tree_key(api.task_node_tree_namespace(node)):
                    raise TaskDomainError("选中节点已移动，请刷新后重试", code="BATCH_SOURCE_TREE_CONFLICT", status=409)
                if node.task_id not in contents:
                    contents[node.task_id] = api._task_by_id(node.task_id)
                node.task = contents[node.task_id]
                if node.display_type == display_type:
                    continue
                if not api.can_move_task_node(request, node, workspace) or not api.can_edit_task(request, node.task, workspace):
                    raise TaskDomainError("没有转换全部选中节点的权限", code="NODE_CONVERT_FORBIDDEN", status=403)
                nodes.append(node)
            check_conversion_versions(versions, contents.values())
            # Authorize against the original selection, then detach originals
            # together so selecting an original plus a reference is order-free.
            if display_type == TaskTreeNode.DISPLAY_LABEL:
                from .task_label_conversion import demote_tasks
                originals = {node.task_id: node.task for node in nodes if api.is_original_task_node(node)}
                demote_tasks(request, originals.values(), workspace)
            for node in nodes:
                node.refresh_from_db()
                if node.display_type == display_type:
                    continue
                api._change_task_node_presentation(request, node, node.task, display_type, employees, workspace)
            revision = api.bump_workspace_revision(workspace, actor_id=api.request_actor_id(request)) if nodes else workspace.revision
        return JsonResponse({"ok": True, "updatedNodeIds": [str(node.pk) for node in nodes],
            "revision": revision, "orgRevision": org_revision})
    except TaskDomainError as exc:
        return api._domain_error(exc)
    except api.AuthOrgClientError as exc:
        return api._org_error(exc)


@csrf_exempt
@require_http_methods(["POST"])
def update_selected_tasks(request):
    from . import task_views as api
    try:
        payload = api._body(request)
        if not isinstance(payload, dict):
            raise TaskDomainError("请求 JSON 格式错误", code="INVALID_JSON")
        specs, changes = payload.get("tasks"), payload.get("changes")
        allowed = {"assigneeUserIds", "assigneeDepartmentId", "startDate", "estimatedCompletionDate"}
        if not isinstance(changes, dict) or not changes or set(changes) - allowed:
            raise TaskDomainError("请选择要修改的负责人或日期", code="INVALID_BATCH_FIELDS")
        if not isinstance(specs, list) or not 1 <= len(specs) <= 100:
            raise TaskDomainError("一次请选择 1 至 100 个任务", code="INVALID_BATCH_SOURCES")
        versions = {}
        for spec in specs:
            if not isinstance(spec, dict):
                raise TaskDomainError("无效的任务列表", code="INVALID_BATCH_SOURCES")
            pk = api._parse_optional_id(spec.get("id"), field="任务ID")
            if pk is None or (pk in versions and versions[pk] != spec.get("version")):
                raise TaskDomainError("任务版本不一致，请刷新后重试", code="TASK_VERSION_CONFLICT", status=409)
            versions[pk] = spec.get("version")
        workspace = api.get_or_create_workspace(request)
        api._lock_revision(payload, workspace, task_content_only=True)
        _, _, org_revision = api._preflight_directory_mutation(request, payload)
        with transaction.atomic():
            workspace = TaskWorkspace.objects.select_for_update().get(pk=workspace.pk)
            api._lock_revision(payload, workspace, task_content_only=True)
            departments, employees, org_revision = api._refresh_directory_mutation(request, payload, org_revision)
            tasks = [api._task_by_id(pk) for pk in sorted(versions)]
            # Authorize the complete selection before changing any assignee;
            # changing one task must not affect authorization of the next.
            for task in tasks:
                if not api.can_view_task(request, task, workspace):
                    raise TaskDomainError("选中任务不存在或无权查看", code="TASK_NOT_FOUND", status=404)
                if not api.can_edit_task(request, task, workspace) and not (
                    set(changes) <= {"assigneeUserIds", "assigneeDepartmentId"} and api.can_transfer_task(task, request)
                ):
                    raise TaskDomainError("没有修改全部选中任务的权限", code="TASK_EDIT_FORBIDDEN", status=403)
                if not task.is_task:
                    raise TaskDomainError("标签不参与任务信息批量修改", code="TASK_FIELDS_NOT_ENABLED")
                api._lock_task_version({"version": versions[task.pk]}, task)
            fields = {}
            if "startDate" in changes:
                fields["start_date"] = api._normalize_start_date(changes["startDate"])
            if "estimatedCompletionDate" in changes:
                fields["estimated_completion_date"] = api._normalize_estimated_completion_date(changes["estimatedCompletionDate"])
            from .task_deadline_workflow import required_date_edit
            for task in tasks:
                due = fields.get("estimated_completion_date", task.estimated_completion_date)
                required_date_edit(request, task, due)
                start = fields.get("start_date", task.start_date)
                if start and due and start > due:
                    required_date_edit(request, task, None)
            assignments = {}
            changed_documents = set()
            automatic_acceptances = []
            if {"assigneeUserIds", "assigneeDepartmentId"}.intersection(changes):
                from .task_assignment import normalize_assignment
                from .task_permissions import task_source_namespace
                for task in tasks:
                    assignments[task.pk] = normalize_assignment(
                        namespace=task_source_namespace(task), departments=departments, request=request,
                        people=changes.get("assigneeUserIds", []),
                        department_id=changes.get("assigneeDepartmentId"), employees=employees)
                    people, department = assignments[task.pk]
                    if not api.can_transfer_task(task, request) and (
                        [row["id"] for row in people] != [row["userId"] for row in api._task_assignee_items(task)]
                        or (department.pk if department else None) != task.assignee_department_id
                    ):
                        raise TaskDomainError("当前阶段不能分配或转交任务", code="TASK_TRANSFER_FORBIDDEN", status=403)
            for task in tasks:
                before = api._task_history_snapshot(task)
                from .task_acceptance_references import assignment_snapshot, detach_reassigned_references
                previous_assignment = assignment_snapshot(task) if task.pk in assignments else None
                for field, value in fields.items():
                    setattr(task, field, value)
                if task.pk in assignments:
                    assignees, department = assignments[task.pk]
                    api._replace_task_assignees(task, assignees, request=request)
                    task.assignee_department = department
                    task.assignee_department_name = department.name if department else ""
                task.version += 1
                task.actor_user_id = api.request_actor_id(request)
                task.save(update_fields=[*fields, "assignee_user_id", "assignee_user_name",
                    "assignee_department", "assignee_department_name",
                    "version", "actor_user_id", "updated_at"])
                if task.pk in assignments:
                    changed_documents.update(detach_reassigned_references(request, task, previous_assignment, workspace,
                        (departments, employees, org_revision)))
                from .task_acceptance_positions import complete_automatic_acceptance, visible_automatic_acceptance
                placement = complete_automatic_acceptance(request, task, workspace)
                if placement:
                    changed_documents.update(placement["mapVersions"])
                    if visible_automatic_acceptance(request, task, placement):
                        automatic_acceptances.append({"taskId": str(task.pk), "placement": placement,
                            "receiptId": f"automatic:{task.pk}:{task.version}"})
                after = api._task_history_snapshot(task)
                diff = api._task_history_changes(before, after, api.TASK_HISTORY_FIELDS)
                if diff:
                    api.record_history(request, target_type=TaskHistoryLog.TARGET_TASK,
                        target_id=task.pk, target_name=task.content, action="updated", action_label="批量修改任务信息",
                        summary=api.history_summary("批量修改任务信息", changes=diff),
                        details={"changes": diff, "before": api._compact_task_history_snapshot(before),
                                 "after": api._compact_task_history_snapshot(after), "batch": True})
            revision = api.bump_workspace_revision(workspace, actor_id=api.request_actor_id(request))
        # Assigning away a task can remove the caller's access. Never return its
        # content using permissions cached before the mutation.
        from .task_document_views import mutation_documents
        return JsonResponse({"ok": True, "updatedTaskIds": [str(pk) for pk in versions],
            "revision": revision, "orgRevision": org_revision,
            **({"automaticAcceptances": automatic_acceptances, "reloadWorkspace": True} if automatic_acceptances else {}),
            "unavailableTaskIds": [str(task.pk) for task in tasks if not api.can_view_task(request, task, workspace)],
            **mutation_documents(request, workspace, changed_documents)})
    except TaskDomainError as exc:
        return api._domain_error(exc)
    except api.AuthOrgClientError as exc:
        return api._org_error(exc)


@csrf_exempt
@require_http_methods(["POST"])
def group_selected_nodes(request):
    from . import task_views as api
    try:
        payload = api._body(request)
        if not isinstance(payload, dict):
            raise TaskDomainError("请求 JSON 格式错误", code="INVALID_JSON")
        name = api.normalize_content(payload.get("name"))
        display_type = payload.get("displayType", "label")
        if display_type not in ("label", "task"):
            raise TaskDomainError("无效的父节点类型", code="INVALID_NODE_DISPLAY_TYPE")
        is_task = display_type == "task"
        parent_kind = "任务" if is_task else "标签"
        _, specs = api._batch_transfer_source_specs({**payload, "mode": "move"})
        if any(spec["kind"] != "task" for spec in specs):
            raise TaskDomainError("请选择同一父级下的任务或标签", code="INVALID_BATCH_SOURCES")
        workspace = api.get_or_create_workspace(request)
        api._lock_revision(payload, workspace)
        _, _, org_revision = api._preflight_directory_mutation(request, payload)
        with transaction.atomic():
            workspace = TaskWorkspace.objects.select_for_update().get(pk=workspace.pk)
            api._lock_revision(payload, workspace)
            _, employees, org_revision = api._refresh_directory_mutation(request, payload, org_revision)
            nodes = []
            for spec in specs:
                node = api._task_node_by_id(spec["id"])
                api._lock_task_node_version({"nodeVersion": spec["nodeVersion"]}, node)
                if not api.can_view_task_node(request, node, workspace):
                    raise TaskDomainError("选中节点不存在或无权查看", code="TASK_NODE_NOT_FOUND", status=404)
                if not api.can_move_task_node(request, node, workspace):
                    raise TaskDomainError("没有整理全部选中节点的权限", code="TASK_NODE_MOVE_FORBIDDEN", status=403)
                if spec["sourceTreeKey"] != api._task_node_tree_key(api.task_node_tree_namespace(node)):
                    raise TaskDomainError("选中节点已移动，请刷新后重试", code="BATCH_SOURCE_TREE_CONFLICT", status=409)
                nodes.append(node)
            first = nodes[0]
            namespace = api.task_node_tree_namespace(first)
            container = api._task_node_container(first)
            if any(api._task_node_container(node) != container or api.task_node_tree_namespace(node) != namespace for node in nodes):
                raise TaskDomainError("新建父节点只能整理同一父级下的节点", code="GROUP_SIBLINGS_REQUIRED")
            if not api.can_create_task_node(request, namespace=namespace, parent_node=first.parent_node,
                    category=first.category, workspace=workspace):
                raise TaskDomainError("没有在此位置新增节点的权限", code="TASK_NODE_CREATE_FORBIDDEN", status=403)
            members = api._task_node_container_members(container, for_update=True)
            selected_ids = {node.pk for node in nodes}
            node_by_id = {node.pk: node for node in nodes}
            nodes = [node_by_id[row.pk] for kind, row in members if kind == "node" and row.pk in selected_ids]
            before = [{"kind": "task", "id": str(node.pk), "before": api._task_node_history_snapshot(node.pk)} for node in nodes]
            actor = api.request_actor_id(request)
            assignees = api.normalize_assignees(api._default_task_assignee_ids(request, namespace[0]),
                employees=employees) if is_task else []
            primary = assignees[0] if assignees else None
            parent_content = TaskItem.objects.create(content=name, is_task=is_task,
                workflow_stage=TaskItem.WORKFLOW_STAGE_PROCESSING if is_task else "",
                start_date=api.timezone.localdate() if is_task else None,
                assignee_user_id=primary["id"] if primary else "", assignee_user_name=primary["name"] if primary else "",
                estimated_completion_date=None, completion_confirmation_required=False,
                personal_work_owner_id=api._personal_work_creation_owner(namespace),
                origin_scope=namespace[0], origin_department_id=namespace[1],
                **api._default_task_initiator(request, namespace),
                created_by_user_id=api.request_user_id(request), created_by_name=api.request_user_name(request),
                actor_user_id=actor)
            parent = TaskTreeNode.objects.create(task=parent_content, display_type=display_type,
                parent_node=first.parent_node, category=first.category,
                tree_scope=namespace[0], tree_department_id=namespace[1], tree_user_id=namespace[2], tree_view_id=namespace[3],
                created_by=actor, updated_by=actor)
            if is_task:
                api._replace_task_assignees(parent_content, assignees, request=request, newly_created=True)
                api._create_task_process_record(parent_content, request,
                    action=api.TaskProcessRecord.ACTION_CREATED,
                    from_stage=parent_content.workflow_stage, to_stage=parent_content.workflow_stage)
            for index, node in enumerate(nodes):
                api.validate_task_node_parent(node, parent, category=first.category, destination_namespace=namespace)
                node.parent_node = parent
                node.sort_order = index
                node.version += 1
                node.updated_by = actor
                node.save(update_fields=["parent_node", "sort_order", "version", "updated_by", "updated_at"])
            grouped, inserted = [], False
            for kind, row in members:
                if kind == "node" and row.pk in selected_ids:
                    if not inserted:
                        grouped.append(("node", parent))
                        inserted = True
                else:
                    grouped.append((kind, row))
            api._reindex_task_node_container_members(grouped, actor_id=actor)
            for entry in before:
                entry["after"] = api._task_node_history_snapshot(int(entry["id"]))
            history = api.record_history(request, target_type=TaskHistoryLog.TARGET_TASK,
                target_id=parent_content.pk, target_name=name, node_id=parent.pk, action="nodes_grouped",
                action_label=f"新建父{parent_kind}", summary=f"将 {len(nodes)} 个同级节点归入「{name}」",
                details={"entries": before, "groupNodeId": str(parent.pk), "displayType": display_type,
                    "siblingOrder": [{"kind": kind, "id": str(row.pk)} for kind, row in members],
                    "undo": api._undo_marker(workspace, "tree_nodes_grouped")})
            for node, entry in zip(nodes, before):
                api.record_history(request, target_type=TaskHistoryLog.TARGET_TASK,
                    target_id=node.task_id, target_name=node.task.content, node_id=node.pk,
                    action="node_grouped", action_label=f"归入新父{parent_kind}",
                    summary=f"归入「{name}」，原下级保留", details=entry)
            revision = api.bump_workspace_revision(workspace, actor_id=actor)
        return JsonResponse({"ok": True, "nodeId": str(parent.pk), "revision": revision,
            "orgRevision": org_revision, "undo": api._undo_response(history, f"撤销新建父{parent_kind}", revision)})
    except TaskDomainError as exc:
        return api._domain_error(exc)
    except api.AuthOrgClientError as exc:
        return api._org_error(exc)


def undo_group_nodes(request, workspace, history, details):
    from . import task_views as api
    parent = api._task_node_by_id(int(details["groupNodeId"]))
    if not api.can_remove_task_node(request, parent, workspace):
        api._undo_error("当前没有撤销分组的权限", code="UNDO_FORBIDDEN", status=403)
    container = api._task_node_container(parent)
    # Keep the new parent active until the normal move authorization has checked
    # its children. Restore the original sibling order after removing the label.
    result = api._undo_tree_nodes_batch_move(request, workspace, history, details)
    parent.is_deleted = True
    parent.version += 1
    parent.updated_by = api.request_actor_id(request)
    parent.save(update_fields=["is_deleted", "version", "updated_by", "updated_at"])
    sibling_order = {(entry["kind"], int(entry["id"])): index
                     for index, entry in enumerate(details["siblingOrder"])}
    members = api._task_node_container_members(container, for_update=True)
    api._reindex_task_node_container_members(sorted(members,
        key=lambda member: sibling_order.get((member[0], member[1].pk), len(sibling_order))),
        actor_id=api.request_actor_id(request))
    parent.task.is_deleted = True
    parent.task.version += 1
    parent.task.actor_user_id = api.request_actor_id(request)
    parent.task.save(update_fields=["is_deleted", "version", "actor_user_id", "updated_at"])
    return result
