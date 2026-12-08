"""Atomic deletion of a mixed selection, with stable original/reference identity."""

from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from .models import TaskItem, TaskTreeNode, TaskWorkspace, TaskHistoryLog
from .task_permissions import TaskDomainError
from .task_identity import delete_todo_positions, restore_todo_positions
from .label_lifecycle import retire_unplaced_labels


def delete_contents(request, tasks):
    """Caller authorizes originals and removes their ordinary tree positions first."""
    from . import task_views as api
    deleted, dated = [], {}
    for task in tasks:
        before = api._compact_task_history_snapshot(api._task_history_snapshot(task))
        for change in delete_todo_positions(task.pk):
            if change["id"] in dated:
                dated[change["id"]]["versionAfter"] = change["versionAfter"]
            else:
                dated[change["id"]] = change
        task.is_deleted = True
        task.version += 1
        task.actor_user_id = api.request_actor_id(request)
        task.save(update_fields=["is_deleted", "version", "actor_user_id", "updated_at"])
        deleted.append({"id": str(task.pk), "versionAfter": task.version})
        api.record_history(request, target_type=TaskHistoryLog.TARGET_TASK,
            target_id=task.pk, target_name=task.content, action="deleted",
            action_label="删除任务", summary="随选中节点整体删除任务及全部引用位置",
            details={"before": before, "batch": True})
    return deleted, list(dated.values())


@csrf_exempt
@require_http_methods(["POST"])
def delete_selection(request):
    from . import task_views as api
    try:
        payload = api._body(request)
        if not isinstance(payload, dict):
            raise TaskDomainError("请求 JSON 格式错误", code="INVALID_JSON")
        _, specs = api._batch_transfer_source_specs({**payload, "mode": "copy"})
        if any(spec["kind"] != "task" for spec in specs):
            raise TaskDomainError("请选择任务或标签节点", code="INVALID_BATCH_SOURCES")
        workspace = api.get_or_create_workspace(request)
        api._lock_revision(payload, workspace)
        _, _, org_revision = api._preflight_directory_mutation(request, payload)
        with transaction.atomic():
            workspace = TaskWorkspace.objects.select_for_update().get(pk=workspace.pk)
            api._lock_revision(payload, workspace)
            _, _, org_revision = api._refresh_directory_mutation(request, payload, org_revision)
            selected, contents = [], {}
            for spec, raw in zip(specs, payload["sources"]):
                node = api._task_node_by_id(spec["id"])
                api._lock_task_node_version({"nodeVersion": spec["nodeVersion"]}, node)
                if not api.can_view_task_node(request, node, workspace):
                    raise TaskDomainError("选中节点不存在或无权查看", code="TASK_NODE_NOT_FOUND", status=404)
                if spec["sourceTreeKey"] != api._task_node_tree_key(api.task_node_tree_namespace(node)):
                    raise TaskDomainError("选中节点已移动，请刷新后重试", code="BATCH_SOURCE_TREE_CONFLICT", status=409)
                original = node.display_type == TaskTreeNode.DISPLAY_TASK and node.pk == node.task.original_node_id
                if original:
                    if not api.can_delete_task(request, node.task, workspace):
                        raise TaskDomainError("没有删除全部选中任务的权限", code="TASK_DELETE_FORBIDDEN", status=403)
                    api._lock_task_version({"version": raw.get("taskVersion")}, node.task)
                    contents[node.task_id] = node.task
                elif not api.can_remove_task_node(request, node, workspace):
                    raise TaskDomainError("没有删除或移除全部选中节点的权限", code="TASK_NODE_REMOVE_FORBIDDEN", status=403)
                selected.append(node)

            # Include every occurrence only for selected originals. A selected
            # label or reference never deletes other positions or descendants.
            removed = {node.pk: node for node in selected}
            for node in TaskTreeNode.objects.select_for_update().select_related("task").filter(task_id__in=contents, is_deleted=False):
                removed[node.pk] = node
            tracked = {("node", pk) for pk in removed}
            for node in removed.values():
                for container in (api._task_node_container(node), ("node", node.pk)):
                    tracked.update((kind, row.pk) for kind, row in api._task_node_container_members(container, for_update=True))

            def snapshot(kind, pk):
                return api._task_node_history_snapshot(pk) if kind == "node" else api._category_history_snapshot(pk)

            before = {key: snapshot(*key) for key in sorted(tracked)}

            def depth(node):
                seen, count = set(), 0
                while node.parent_node_id:
                    if node.pk in seen:
                        raise TaskDomainError("节点层级存在循环", code="TASK_NODE_CYCLE")
                    seen.add(node.pk)
                    count += 1
                    node = node.parent_node
                return count

            actor = api.request_actor_id(request)
            for original in sorted(removed.values(), key=depth, reverse=True):
                node = api._task_node_by_id(original.pk)
                api._promote_task_node_children(node, actor_id=actor)
                node.is_deleted = True
                node.version += 1
                node.updated_by = actor
                node.save(update_fields=["is_deleted", "version", "updated_by", "updated_at"])
            changes = []
            for (kind, pk), prior in before.items():
                after = snapshot(kind, pk)
                if prior != after:
                    changes.append({"kind": kind, "id": str(pk), "before": prior, "after": after})
            deleted_tasks, dated_changes = delete_contents(request, contents.values())
            deleted_labels = retire_unplaced_labels(request, [node.task_id for node in selected])
            first = selected[0]
            for node in selected:
                if node.task_id not in contents:
                    api.record_history(request, target_type=TaskHistoryLog.TARGET_TASK,
                        target_id=node.task_id, target_name=node.task.content, node_id=node.pk,
                        action="node_removed_in_batch", action_label="随整体操作删除/移除",
                        summary="删除标签或移除当前引用，保留未选中下级和其他有效位置")
            history = api.record_history(request, target_type=TaskHistoryLog.TARGET_TASK,
                target_id=first.task_id, target_name=first.task.content, node_id=first.pk,
                action="nodes_batch_deleted", action_label="删除/移除全部选中节点",
                summary=f"处理 {len(selected)} 个选中节点，其中全局删除 {len(contents)} 个任务",
                details={"changes": changes, "removedNodeIds": [str(pk) for pk in removed],
                    "deletedTasks": deleted_tasks, "datedChanges": dated_changes, "deletedLabels": deleted_labels,
                    "undo": api._undo_marker(workspace, "tree_nodes_batch_deleted")})
            revision = api.bump_workspace_revision(workspace, actor_id=actor)
        return JsonResponse({"ok": True, "removedNodeIds": [str(pk) for pk in removed],
            "deletedTaskIds": [str(pk) for pk in contents], "revision": revision,
            "orgRevision": org_revision,
            "undo": api._undo_response(history, "撤销整体删除/移除", revision)})
    except TaskDomainError as exc:
        return api._domain_error(exc)
    except api.AuthOrgClientError as exc:
        return api._org_error(exc)


def undo_delete_selection(request, workspace, history, details):
    from . import task_views as api
    deleted_ids = []
    for entry in details.get("deletedTasks", []):
        task = TaskItem.objects.select_for_update().filter(pk=entry["id"]).first()
        if task is None or not task.is_deleted or task.version != entry["versionAfter"]:
            api._undo_error("被删除任务的状态已经变化，无法撤销")
        task.is_deleted = False
        if not api.can_delete_task(request, task, workspace):
            api._undo_error("当前没有恢复任务的权限", code="UNDO_FORBIDDEN", status=403)
        task.version += 1
        task.actor_user_id = api.request_actor_id(request)
        task.save(update_fields=["is_deleted", "version", "actor_user_id", "updated_at"])
        deleted_ids.append(task.pk)
    restore_todo_positions(details.get("datedChanges", []))
    return api._undo_tree_nodes_batch_remove(request, workspace, history,
        {**details, "deletedTaskIds": deleted_ids})
