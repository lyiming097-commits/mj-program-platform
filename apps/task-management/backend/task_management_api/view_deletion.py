"""Owner-confirmed, atomic teardown of a custom view and its source contents."""
from collections import Counter, defaultdict
import hashlib
import json

from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.db.models import F, Q
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET

from .models import (TaskCategory, TaskHistoryLog, TaskItem, TaskPoolState,
                     TaskTodoTimelineVersion, TaskTreeNode, TaskUserView, TaskWorkspace)
from .task_identity import delete_todo_positions_many, prune_content_positions
from .task_permissions import TaskDomainError
from .label_lifecycle import position_counts, retire_unplaced_labels


def owned_view(api, request, view_id, *, lock=False):
    query = TaskUserView.objects.select_for_update() if lock else TaskUserView.objects
    view = query.filter(pk=view_id, owner_user_id=api.request_user_id(request), is_deleted=False).first()
    if view is None:
        raise TaskDomainError("视图不存在", code="VIEW_NOT_FOUND", status=404)
    if view.key:
        raise TaskDomainError("固定视图不能删除", code="FIXED_VIEW", status=403)
    return view


def deletion_plan(api, request, view, workspace):
    if workspace.document_storage_version:
        from .task_document_lifecycle import deletion_plan as document_plan
        return document_plan(api, request, view, workspace)
    # The creation source is immutable. A task moved out of this view still
    # belongs to this teardown; an external task moved in never does.
    contents = list(TaskItem.objects.filter(source_view=view, is_deleted=False).order_by("id"))
    content_ids = {task.pk for task in contents}
    keys = {str(pk) for pk in content_ids}
    categories = list(TaskCategory.objects.filter(tree_view=view, is_active=True).order_by("id"))
    nodes = list(TaskTreeNode.objects.filter(tree_view=view, is_deleted=False)
                 .select_related("task", "task__source_view").order_by("id"))
    occurrences = list(TaskTreeNode.objects.filter(task_id__in=content_ids, is_deleted=False).order_by("id"))
    local_counts = Counter(node.task_id for node in nodes)
    live_views = set(TaskUserView.objects.filter(is_deleted=False).values_list("pk", flat=True))
    counts = Counter(str(node.task_id) for node in occurrences
                     if node.tree_view_id is None or node.tree_view_id in live_views)
    dated, parked = [], []
    if keys:
        for row in TaskTodoTimelineVersion.objects.filter(is_archived=False).order_by("id"):
            if prune_content_positions(row.categories, row.task_placements, keys) is not None:
                dated.append(row)
                counts.update(position_counts(row.categories, row.task_placements, keys))
        for row in TaskPoolState.objects.order_by("id"):
            if (prune_content_positions(row.categories, {}, keys) is not None
                    or keys.intersection(row.seen_assignments)):
                parked.append(row)
                counts.update(position_counts(row.categories, {}, keys))

    def task_title(task):
        if api.can_view_task(request, task, workspace):
            return task.content
        return "无权查看的引用任务" if task.is_task else "无权查看的标签"

    source_items = [{"id": str(task.pk), "title": task_title(task),
                     "kind": "task" if task.is_task else "label",
                     "inViewCount": local_counts[task.pk],
                     "otherPositionCount": max(0, counts[str(task.pk)] - local_counts[task.pk])}
                    for task in contents if task.is_task or counts[str(task.pk)]]
    external = {}
    labels = [{"id": f"category:{row.pk}", "title": row.name} for row in categories]
    for node in nodes:
        if node.task_id in content_ids:
            continue
        if node.display_type == "label" or not node.task.is_task:
            labels.append({"id": f"node:{node.pk}", "title": task_title(node.task)})
        else:
            item = external.setdefault(node.task_id, {
                "id": str(node.task_id), "title": task_title(node.task), "positionCount": 0,
            })
            item["positionCount"] += 1

    # Include versions and full affected structures, not just totals. No private
    # structure outside this view is returned; it only participates in the hash.
    signature = {
        "view": [view.pk, view.name, view.owner_user_id],
        "contents": [[row.pk, row.version, row.updated_at] for row in contents],
        "nodes": [[row.pk, row.version, row.task_id, row.task.version, row.parent_node_id,
                   row.category_id, row.display_type] for row in nodes],
        "categories": [[row.pk, row.updated_at, row.parent_id, row.parent_node_id] for row in categories],
        "occurrences": [[row.pk, row.version, row.parent_node_id, row.category_id, row.tree_view_id]
                        for row in occurrences],
        "dates": [[row.pk, row.version, row.categories, row.task_placements] for row in dated],
        "pools": [[row.pk, row.version, row.categories, row.seen_assignments] for row in parked],
    }
    digest = hashlib.sha256(json.dumps(signature, cls=DjangoJSONEncoder, sort_keys=True,
                                      ensure_ascii=False).encode()).hexdigest()
    preview = {
        "viewId": str(view.pk), "viewName": view.name, "previewDigest": digest,
        "sourceContents": source_items, "externalReferences": list(external.values()), "labels": labels,
        "counts": {"tasks": sum(task.is_task for task in contents),
                   "labels": len(labels) + sum(item["kind"] == "label" for item in source_items),
                   "externalTasks": len(external),
                   "externalPositions": sum(item["positionCount"] for item in external.values()),
                   "otherPositions": sum(item["otherPositionCount"] for item in source_items),
                   "localNodes": len(nodes) + len(categories)},
    }
    return preview, contents, categories, nodes


@require_GET
def view_deletion_preview(request, view_id):
    from . import task_views as api
    try:
        owned_view(api, request, view_id)
        _, _, org_revision = api._org_snapshot(request, required=True)
        workspace = api.get_or_create_workspace(request)
        with transaction.atomic():
            workspace = TaskWorkspace.objects.select_for_update().get(pk=workspace.pk)
            view = owned_view(api, request, view_id, lock=True)
            preview, *_ = deletion_plan(api, request, view, workspace)
        return JsonResponse({"ok": True, **preview, "revision": workspace.revision, "orgRevision": org_revision})
    except TaskDomainError as exc:
        return api._domain_error(exc)
    except api.AuthOrgClientError as exc:
        return api._org_error(exc)


def clear_view(api, request, view, contents, categories, nodes):
    from .task_document_workspace import enabled
    if enabled():
        from .task_document_lifecycle import clear_view as clear_document_view
        return clear_document_view(api, request, view, contents)
    actor, now = api.request_actor_id(request), timezone.now()
    ids = {task.pk for task in contents}
    category_ids = {row.pk for row in categories}
    histories = []
    base_details = {"viewId": str(view.pk), "viewName": view.name}
    local_ids = defaultdict(list)
    for node in nodes:
        local_ids[node.task_id].append(node.pk)
    # All local positions disappear together. Do not first promote children
    # into containers that are also being removed (legacy sibling-name
    # constraints could reject that otherwise unnecessary intermediate state).
    TaskTreeNode.objects.filter(tree_view=view, is_deleted=False).update(
        is_deleted=True, version=F("version") + 1, updated_by=actor, updated_at=now)
    TaskCategory.objects.filter(tree_view=view, is_active=True).update(is_active=False, updated_by=actor, updated_at=now)
    for task in contents:
        removed_ids, promoted_ids, _snapshots = api._soft_delete_task_tree_nodes(task, actor_id=actor)
        histories.append({
            "target_type": TaskHistoryLog.TARGET_TASK, "target_id": task.pk,
            "target_name": task.content, "action": "view_source_deleted", "action_label": "删除视图及源内容",
            "summary": f"删除视图「{view.name}」时删除在其中创建的{'任务' if task.is_task else '标签'}「{task.content}」及全部位置",
            "details": {**base_details, "taskVersionBefore": task.version, "removedNodeIds": local_ids[task.pk] + removed_ids,
                        "promotedNodeIds": promoted_ids},
        })

    # Legacy TaskItem parent/category links must not leave surviving external
    # contents attached to a removed source. Modern layout uses TaskTreeNode.
    by_id = {task.pk: task for task in contents}
    for child in TaskItem.objects.select_for_update().filter(
            Q(parent_id__in=ids) | Q(category_id__in=category_ids), is_deleted=False).exclude(pk__in=ids):
        parent_id, seen = child.parent_id, set()
        while parent_id in by_id and parent_id not in seen:
            seen.add(parent_id)
            parent_id = by_id[parent_id].parent_id
        child.parent_id = None if parent_id in seen else parent_id
        if child.category_id in category_ids:
            child.category_id = None
        child.version += 1
        child.actor_user_id = actor
        child.save(update_fields=["parent", "category", "version", "actor_user_id", "updated_at"])

    dated = delete_todo_positions_many(ids)
    pool_changes = []
    if ids:
        keys = {str(pk) for pk in ids}
        for pool in TaskPoolState.objects.select_for_update().order_by("id"):
            pruned = prune_content_positions(pool.categories, {}, keys)
            seen = {pk: stamp for pk, stamp in pool.seen_assignments.items() if pk not in keys}
            if pruned is None and seen == pool.seen_assignments:
                continue
            pool_changes.append({"id": pool.pk, "versionBefore": pool.version, "versionAfter": pool.version + 1})
            if pruned is not None:
                pool.categories = pruned[0]
            pool.seen_assignments = seen
            pool.version += 1
            pool.save(update_fields=["categories", "seen_assignments", "version", "updated_at"])
        TaskItem.objects.filter(pk__in=ids).update(is_deleted=True, version=F("version") + 1,
                                                actor_user_id=actor, updated_at=now)
    if histories:
        # Do not expose other people's private layouts in task history. No undo
        # token: this teardown is not undoable; recovery uses the DB backup.
        histories[0]["details"].update(
            datedChanges=[{"id": row["id"], "versionAfter": row["versionAfter"]} for row in dated],
            poolChanges=pool_changes)
    for node in nodes:
        if node.task_id not in ids:
            histories.append({
                "target_type": TaskHistoryLog.TARGET_TASK, "target_id": node.task_id,
                "target_name": node.task.content, "node_id": node.pk, "action": "view_deleted",
                "action_label": "删除视图", "summary": f"删除视图「{view.name}」中的节点；保留外部内容",
                "details": base_details,
            })
    histories.extend({
        "target_type": TaskHistoryLog.TARGET_CATEGORY, "target_id": row.pk,
        "target_name": row.name, "action": "view_deleted", "action_label": "删除视图",
        "summary": f"删除视图「{view.name}」中的标签「{row.name}」", "details": base_details,
    } for row in categories)
    api.record_histories(request, histories)
    retire_unplaced_labels(request, {node.task_id for node in nodes} - ids)


def delete_view(request, view_id):
    from . import task_views as api
    payload = api._body(request)
    if payload is None:
        return api._error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
    owned_view(api, request, view_id)
    confirmed = payload.get("confirmContent") is True
    org_revision = None
    if confirmed:
        _, _, org_revision = api._preflight_directory_mutation(request, payload)
    workspace = api.get_or_create_workspace(request)
    with transaction.atomic():
        workspace = TaskWorkspace.objects.select_for_update().get(pk=workspace.pk)
        view = owned_view(api, request, view_id, lock=True)
        preview, contents, categories, nodes = deletion_plan(api, request, view, workspace)
        has_content = bool(contents or categories or nodes)
        if has_content and not confirmed:
            return api._error("请核对视图删除清单后确认", status=409, code="VIEW_DELETE_CONFIRM_REQUIRED",
                              contentCount=preview["counts"]["localNodes"])
        if confirmed:
            api._lock_revision(payload, workspace)
            api._refresh_directory_mutation(request, payload, org_revision)
            if payload.get("previewDigest") != preview["previewDigest"]:
                raise TaskDomainError("删除清单已变化或尚未核对，请重新加载清单后确认",
                                      code="VIEW_DELETE_PREVIEW_CHANGED", status=409)
        # Empty views remain compatible with old clients; no content can be
        # silently deleted on that path. The new UI always previews and confirms.
        clear_view(api, request, view, contents, categories, nodes)
        if workspace.document_storage_version:
            from .task_document_lifecycle import has_remaining_positions
            positions_remain = has_remaining_positions(view, contents)
        else:
            positions_remain = (TaskTreeNode.objects.filter(tree_view=view, is_deleted=False).exists()
                or TaskTreeNode.objects.filter(task_id__in=[task.pk for task in contents], is_deleted=False).exists()
                or TaskCategory.objects.filter(tree_view=view, is_active=True).exists())
        if positions_remain or TaskItem.objects.filter(source_view=view, is_deleted=False).exists():
            raise TaskDomainError("视图内容未清空，删除未执行，请刷新后重试", code="VIEW_NOT_EMPTY", status=409)
        view.is_deleted = True
        view.save(update_fields=["is_deleted"])
        revision = api.bump_workspace_revision(workspace, actor_id=api.request_actor_id(request))
    return JsonResponse({"ok": True, "removed": True, "revision": revision,
                         "contentCount": preview["counts"]["localNodes"], "deletedCounts": preview["counts"]})
