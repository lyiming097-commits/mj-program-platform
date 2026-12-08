"""Authorized document storage and atomic structure commands.

No client can write a raw document or a canonical pointer. Commands validate
the complete stored tree, including nodes redacted from the caller's view.
"""
from copy import deepcopy
import hashlib
import json
import uuid

from django.db import connection, transaction
from django.db.models import Q
from django.utils import timezone

from . import task_document as graph
from .models import TaskItem, TaskMindMapDocument, TaskMindMapOperation, TaskWorkspace
from .task_permissions import (TaskDomainError, can_delete_task, can_view_task,
    get_or_create_workspace, request_actor_id, request_user_id, tree_permission_level,
    is_selectable_task_department)


def document_key(scope, department_id=None, owner="", view_id=None, *, kind="tree", day=None):
    if scope == "company" and kind == "tree":
        return "company"
    if scope == "department" and department_id and kind == "tree":
        return f"department:{department_id}"
    if scope == "person" and owner:
        if view_id and kind == "tree":
            return f"view:{view_id}"
        if kind == "daily" and day:
            return f"daily:{owner}:{day.isoformat()}"
        if kind in {"tree", "collection", "memo", "pool"}:
            return f"{kind}:{owner}"
    raise TaskDomainError("脑图归属无效", code="INVALID_MAP_SCOPE")


def require_access(request, document, workspace, *, write=False):
    if document.deleted_at:
        raise TaskDomainError("脑图不存在", code="MAP_NOT_FOUND", status=404)
    # Administrator capabilities never revive an archived source namespace.
    # Virtual documents must pass these checks before their FK is persisted.
    if document.view_id:
        from .models import TaskUserView
        try:
            view = document.view
        except TaskUserView.DoesNotExist:
            view = None
        if view is None or view.is_deleted or view.owner_user_id != document.owner_user_id:
            raise TaskDomainError("来源视图不存在", code="VIEW_NOT_FOUND", status=404)
    if document.scope == "department":
        from .models import TaskDepartment
        try:
            department = document.department
        except TaskDepartment.DoesNotExist:
            department = None
        if not is_selectable_task_department(department, request=request):
            raise TaskDomainError("部门不存在或已停用", code="DEPARTMENT_NOT_FOUND", status=404)
    level = tree_permission_level(request, document.namespace, workspace)
    if document.kind in {"daily", "collection", "memo", "pool"}:
        # Personal plans are never editable while viewing another user.
        if document.owner_user_id != request_user_id(request):
            from .task_views import _org_snapshot, _personal_work_people
            departments, employees, _ = _org_snapshot(request, required=True)
            allowed = {row["userId"] for row in _personal_work_people(request, departments, employees)}
            level = "view" if document.owner_user_id in allowed else ""
    # Company members can see their assigned tasks without company-tree ACL.
    # Projection below limits this to readable tasks and their ancestor paths.
    if not level and not write and document.scope == "company":
        level = "partial"
    if not level or (write and level != "manage"):
        raise TaskDomainError("没有此脑图的操作权限", code="MAP_FORBIDDEN", status=403)
    return level


def task_map(document, *, lock=False):
    from .task_views import _task_queryset
    ids = graph.task_ids(document.document)
    if lock and ids:
        # Explicit task locks do not lock nullable joined tables in PostgreSQL.
        list(TaskItem.objects.select_for_update().filter(pk__in=ids).order_by("pk").values_list("pk", flat=True))
    return {str(task.pk): task for task in _task_queryset(include_legacy_structure=False).filter(pk__in=ids, is_task=True)}


def require_task_position(request, position, task, workspace):
    """Resolve a document occurrence, applying both document and task ACLs."""
    try:
        prefix, document_id, node_id = position.split(":", 2)
        if prefix != "map" or not node_id:
            raise ValueError
        document_id = uuid.UUID(document_id)
    except (AttributeError, TypeError, ValueError):
        raise TaskDomainError("任务节点ID格式错误", code="INVALID_REQUEST") from None
    document = TaskMindMapDocument.objects.select_related("view", "department").filter(
        pk=document_id, deleted_at=None).first()
    if document is not None:
        try:
            require_access(request, document, workspace)
        except TaskDomainError:
            document = None
    row = graph.index(document.document).get(node_id) if document is not None else None
    if (row is None or row["type"] not in {"task", "reference"}
            or row.get("taskId") != str(task.pk) or not can_view_task(request, task, workspace)
            or (row["type"] == "task" and (task.original_document_id != document.pk
                or task.original_document_node_id != node_id))):
        raise TaskDomainError("任务节点不存在或无权查看", code="TASK_NODE_NOT_FOUND", status=404)
    return f"map:{document.pk}:{node_id}"


def _check_revision(document, versions):
    if not isinstance(versions, dict):
        raise TaskDomainError("缺少脑图版本", code="MAP_REVISION_REQUIRED", status=409)
    value = versions.get(str(document.pk))
    if type(value) is not int or value != document.revision:
        raise TaskDomainError("脑图已发生变化，请核对后重试", code="MAP_REVISION_CONFLICT", status=409)


def _check_task_version(task, versions):
    if not isinstance(versions, dict):
        raise TaskDomainError("任务版本格式无效", code="INVALID_MAP_COMMAND")
    value = versions.get(str(task.pk))
    if type(value) is not int or value != task.version:
        raise TaskDomainError("任务信息已修改，请核对后重试", code="TASK_VERSION_CONFLICT", status=409)


def _require_nodes(request, document, selected, tasks, workspace, *, descendants=False):
    if not isinstance(selected, list) or any(not isinstance(value, str) for value in selected):
        raise TaskDomainError("节点选择无效", code="INVALID_MAP_SELECTION")
    by_id = graph.index(document.document)
    roots = graph.selected_roots(document.document, selected)
    ids = graph.descendants(document.document, roots) if descendants else set(selected)
    for key in ids:
        row = by_id[key]
        if row["type"] != "text":
            task = tasks.get(row["taskId"])
            if not task or not can_view_task(request, task, workspace):
                raise TaskDomainError("分支包含不存在或无权查看的任务", code="MAP_TASK_FORBIDDEN", status=403)
    return roots


def _write(document, data, actor):
    from .task_document_undo import capture_document
    from .task_acceptance_references import assert_retained_receiver_references
    assert_retained_receiver_references([(document, data)])
    capture_document(document)
    graph.validate(data)
    originals = {row["taskId"]: row["id"] for row in data["nodes"] if row["type"] == "task"}
    if originals:
        actual = {str(task.pk): task for task in TaskItem.objects.filter(pk__in=originals, is_task=True, is_deleted=False)}
        if any(key not in actual or actual[key].original_document_id != document.pk
                or actual[key].original_document_node_id != node for key, node in originals.items()):
            raise graph.DocumentError("任务本体指针与脑图位置不一致")
    document.document = data
    document.task_ids = graph.task_ids(data)
    document.revision += 1
    document.updated_by = actor
    document.save(update_fields=["document", "task_ids", "revision", "updated_by", "updated_at"])


def _history_positions(document_id, data):
    """Location metadata only; ancestor titles may contain protected content."""
    by_id = graph.index(data)
    sibling_counts, ordinal = {}, {}
    for row in data["nodes"]:
        parent = row["parentId"]
        ordinal[row["id"]] = sibling_counts.get(parent, 0)
        sibling_counts[parent] = ordinal[row["id"]] + 1
    result = {}
    for row in data["nodes"]:
        if row["type"] == "text":
            continue
        path, revisions, order = [], [], []
        current = row
        while current:
            path.append(current["id"])
            revisions.append(current.get("version", 1))
            order.append(ordinal[current["id"]])
            current = by_id.get(current["parentId"])
        result[row["id"]] = {
            "taskId": row["taskId"], "type": row["type"], "path": path,
            "revisions": revisions, "order": order,
            "location": {"documentId": str(document_id), "nodeId": row["id"],
                "parentNodeId": row["parentId"], "ancestorNodeIds": path[1:],
                "siblingIndex": ordinal[row["id"]]},
        }
    return result


def _record_structure_history(request, state, operation_id, *, is_undo=False, is_redo=False):
    """Audit each occurrence in its own authorized document, in this transaction.

    Cross-document transfers get a local removal and addition sharing the
    operation ID. Neither row reveals another user's private tree or undo JSON.
    """
    from . import task_views as api
    changes = []
    for document in TaskMindMapDocument.objects.filter(pk__in=state["maps"]):
        before = _history_positions(document.pk, state["maps"][str(document.pk)]["before"])
        after = _history_positions(document.pk, document.document)
        for key in sorted(before.keys() | after.keys()):
            old, new = before.get(key), after.get(key)
            if old and new and old["taskId"] == new["taskId"]:
                if old["type"] == new["type"] and old["path"] == new["path"] and (old["order"] == new["order"]
                        or old["revisions"] == new["revisions"]):
                    continue
                action, label = (("map_node_moved", "移动任务节点") if old["type"] == new["type"]
                    else ("map_node_converted", "切换节点形态"))
            elif new:
                action, label = "map_node_added", "添加任务节点" if new["type"] == "task" else "添加任务引用"
            else:
                action, label = "map_node_removed", "移除任务节点" if old["type"] == "task" else "移除任务引用"
            if is_undo:
                action, label = action + "_undone", "撤销整理任务节点"
            elif is_redo:
                action, label = action + "_redone", "恢复整理任务节点"
            row = new or old
            changes.append({"target_type": "task", "target_id": row["taskId"],
                "node_id": f"map:{document.pk}:{key}", "action": action,
                "action_label": label, "summary": label,
                "details": {"operationId": str(operation_id), "documentId": str(document.pk), "isUndo": is_undo, "isRedo": is_redo,
                    "beforeType": old["type"] if old else None, "afterType": new["type"] if new else None,
                    "beforePosition": old["location"] if old else None,
                    "afterPosition": new["location"] if new else None}})
    if not changes:
        return
    tasks = {str(task.pk): task for task in TaskItem.objects.filter(
        pk__in={row["target_id"] for row in changes}).prefetch_related("assignees")}
    for entry in changes:
        task = tasks.get(entry["target_id"])
        entry["target_name"] = task.content if task else ""
        if task:
            entry["details"].update(workflowStage=task.workflow_stage,
                workflowState=api._task_workflow_state(task), taskVersion=task.version)
    api.record_histories(request, changes)


def _bind(task, document, node_id, *, creation=False):
    from .task_document_undo import capture_task
    capture_task(task, created=creation)
    values = {"original_document_id": document.pk, "original_document_node_id": node_id}
    if creation:
        values.update(source_scope=document.scope, source_department_id=document.department_id,
            source_user_id=document.owner_user_id, source_view_id=document.view_id)
    TaskItem.objects.filter(pk=task.pk).update(**values)
    for key, value in values.items():
        setattr(task, key, value)


def _create_task(request, document, fields, employees, departments, workspace):
    from . import task_views as api
    from .task_assignment import normalize_assignment
    from .task_people import normalize_participants, replace_participants
    from .models import TaskProcessRecord, TaskRecipient
    if not isinstance(fields, dict):
        raise TaskDomainError("任务字段格式错误", code="INVALID_TASK")
    allowed = {"content", "detailHtml", "assigneeUserIds", "assigneeUserId", "assigneeDepartmentId",
        "participantUserIds", "startDate", "estimatedCompletionDate", "planningHorizon", "taskLabels",
        "completionConfirmationRequired", "recipients"}
    if set(fields) - allowed:
        raise TaskDomainError("新建任务包含不支持的字段", code="INVALID_TASK_FIELDS")
    if document.kind == "daily":
        api.todo_timeline.require_task_creation_date(document.effective_date)
    namespace = document.namespace
    assignees, department = normalize_assignment(namespace=namespace, departments=departments, request=request,
        department_id=fields.get("assigneeDepartmentId"),
        people=api._assignee_payload(fields, fallback=api._default_task_assignee_ids(request, document.scope)),
        employees=employees)
    detail_html, detail_text = api._normalize_task_detail(fields.get("detailHtml", ""))
    start = api._normalize_start_date(fields["startDate"]) if "startDate" in fields else (
        document.effective_date if document.kind == "daily" else timezone.localdate())
    due = api._normalize_estimated_completion_date(fields.get("estimatedCompletionDate"))
    confirmation = api._strict_boolean_flag(fields, "completionConfirmationRequired", field="完成确认", default=False)
    horizon = api.normalize_planning_horizon(fields.get("planningHorizon", "short"))
    participants = normalize_participants(fields.get("participantUserIds", []), employees)
    recipients = api.normalize_recipients(fields.get("recipients") or [{"type": "employee", "id": request_user_id(request)}], employees=employees,
        origin_scope=document.scope, origin_department=document.department)
    task = TaskItem.objects.create(content=api.normalize_content(fields.get("content")), is_task=True,
        detail_html=detail_html, detail_text=detail_text, origin_scope=document.scope,
        origin_department_id=document.department_id, **api._default_task_initiator(request, namespace),
        source_scope=document.scope, source_department_id=document.department_id,
        source_user_id=document.owner_user_id, source_view_id=document.view_id,
        personal_work_owner_id=api._personal_work_creation_owner(namespace),
        assignee_user_id=assignees[0]["id"] if assignees else "",
        assignee_user_name=assignees[0]["name"] if assignees else "",
        assignee_department=department, assignee_department_name=department.name if department else "",
        start_date=start, estimated_completion_date=due, planning_horizon=horizon,
        task_labels=api.normalize_task_labels(fields.get("taskLabels", [])),
        completion_confirmation_required=confirmation,
        created_by_user_id=request_user_id(request), created_by_name=api.request_user_name(request),
        actor_user_id=request_actor_id(request))
    TaskRecipient.objects.bulk_create([TaskRecipient(task=task, recipient_type=row["type"],
        department=row["department"], target_id=row["id"], target_name=row["name"]) for row in recipients])
    api._replace_task_assignees(task, assignees, request=request, newly_created=True)
    replace_participants(task, participants)
    api._create_task_process_record(task, request, action=TaskProcessRecord.ACTION_CREATED,
        from_stage=task.workflow_stage, to_stage=task.workflow_stage)
    if getattr(task, "_automatic_acceptance_changed", False):
        request.__dict__.setdefault("_task_automatic_acceptances", []).append(task)
    return task


def execute(request, payload):
    """One operation UUID commits all affected documents and business rows."""
    from . import task_views as api
    if not isinstance(payload, dict):
        raise TaskDomainError("请求格式错误", code="INVALID_MAP_OPERATION")
    try:
        operation_id = uuid.UUID(str(payload.get("operationId", "")))
    except (ValueError, TypeError, AttributeError):
        raise TaskDomainError("操作编号无效", code="INVALID_MAP_OPERATION") from None
    user, actor = request_user_id(request), request_actor_id(request)
    if not user:
        raise TaskDomainError("请先登录", code="UNAUTHORIZED", status=401)
    fingerprint = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False,
        separators=(",", ":")).encode()).hexdigest()
    workspace = get_or_create_workspace(request)
    if not workspace.document_storage_version:
        raise TaskDomainError("文档存储尚未启用", code="DOCUMENT_STORAGE_DISABLED", status=409)
    departments, employees, org_revision = api._preflight_directory_mutation(request, payload, node_transfer=True)
    stored_files = []
    prepared = None
    try:
        # Attachment I/O must not hold the shared workspace lock. Commands and
        # source task versions are revalidated inside the transaction below.
        existing_receipt = TaskMindMapOperation.objects.filter(user_id=user, actor_id=actor, operation_id=operation_id).exists()
        if not existing_receipt:
            from .task_document_commands import translate
            preview = translate(request, payload, workspace) if payload.get("method") else payload
            if preview.get("action") == "copy":
                from .task_copy_files import PreparedCopyFiles
                try:
                    identity = uuid.UUID(str(preview.get("mapId")))
                except (ValueError, TypeError, AttributeError):
                    raise TaskDomainError("来源脑图编号无效", code="MAP_NOT_FOUND", status=404) from None
                document = TaskMindMapDocument.objects.select_related("view", "department").filter(pk=identity, deleted_at=None).first()
                if document is None:
                    raise TaskDomainError("来源脑图不存在", code="MAP_NOT_FOUND", status=404)
                require_access(request, document, workspace)
                _check_revision(document, preview.get("mapVersions", {}))
                source_tasks = task_map(document)
                roots = _require_nodes(request, document, preview.get("nodeIds", []), source_tasks, workspace,
                    descendants=preview.get("recursive", True) is not False)
                selected = graph.descendants(document.document, roots) if preview.get("recursive", True) is not False else set(roots)
                prepared = PreparedCopyFiles()
                for row in document.document["nodes"]:
                    if row["id"] in selected and row["type"] != "text":
                        task = source_tasks[row["taskId"]]
                        _check_task_version(task, preview.get("taskVersions", {}))
                        prepared.prepare(task)
                request._task_copy_files = prepared
        with transaction.atomic():
            workspace = TaskWorkspace.objects.select_for_update().get(pk=workspace.pk)
            if not workspace.document_storage_version:
                raise TaskDomainError("文档存储尚未启用", code="DOCUMENT_STORAGE_DISABLED", status=409)
            # The common workspace lock orders graph, task lifecycle, and rollover
            # writes. Document revisions remain independent of unrelated edits.
            receipt = TaskMindMapOperation.objects.filter(user_id=user, actor_id=actor, operation_id=operation_id).first()
            if receipt:
                if receipt.fingerprint != fingerprint:
                    raise TaskDomainError("操作编号已用于其他内容", code="MAP_OPERATION_REUSED", status=409)
                return {"ok": True, "replayed": True, **receipt.result}
            departments, employees, org_revision = api._refresh_directory_mutation(request,
                {**payload, "orgRevision": org_revision}, org_revision)
            from .task_document_undo import recording, finish
            undo_state = {"maps": {}, "tasks": {}, "permissionMaps": []}
            undo_context = recording.set(undo_state)
            try:
                request._task_automatic_acceptances = []
                result = _execute_locked(request, payload, workspace, departments, employees, stored_files)
                from .task_acceptance_positions import complete_automatic_acceptance
                for task in request._task_automatic_acceptances:
                    placement = complete_automatic_acceptance(request, task, workspace)
                    if placement:
                        result.setdefault("automaticAcceptances", []).append({"taskId": str(task.pk),
                            "placement": placement, "receiptId": f"automatic:{task.pk}:{task.version}"})
                        result["mapVersions"].update(placement["mapVersions"])
                finish(undo_state)
                _record_structure_history(request, undo_state, operation_id)
            finally:
                recording.reset(undo_context)
            result["revision"] = api.bump_workspace_revision(workspace, actor_id=actor)
            result["orgRevision"] = org_revision
            if undo_state["maps"] and not result.get("acceptanceCommitted"):
                result["undo"] = {"token": "map:" + str(operation_id), "label": "脑图操作", "revision": result["revision"]}
            if result.get("acceptanceCommitted"):
                undo_state = {}
            TaskMindMapOperation.objects.create(user_id=user, actor_id=actor, operation_id=operation_id,
                fingerprint=fingerprint, result=result, undo_state=undo_state)
            return {"ok": True, **result}
    except Exception:
        for storage, name in stored_files:
            api._delete_task_stored_file(storage, name)
        raise
    finally:
        if prepared is not None:
            prepared.cleanup()
            if getattr(request, "_task_copy_files", None) is prepared:
                del request._task_copy_files


def _execute_locked(request, payload, workspace, departments, employees, stored_files):
    from . import task_views as api
    if payload.get("method"):
        from .task_document_commands import translate
        payload = translate(request, payload, workspace)
    action = payload.get("action")
    if not isinstance(action, str):
        raise TaskDomainError("脑图操作无效", code="INVALID_MAP_ACTION")
    if action == "pool-reference":
        from .pool_acceptance import execute_locked
        return execute_locked(request, payload, workspace)
    if action in {"pool-accept", "pool-arrange", "pool-return"}:
        raise TaskDomainError("拖动仅添加引用，接收请使用任务卡片的接收按钮", code="POOL_ACCEPTANCE_COMMAND_REQUIRED", status=409)
    if not isinstance(payload.get("taskVersions", {}), dict):
        raise TaskDomainError("任务版本格式无效", code="INVALID_MAP_COMMAND")
    if "type" in payload and not isinstance(payload["type"], str):
        raise TaskDomainError("节点类型无效", code="INVALID_MAP_COMMAND")
    versions = payload.get("mapVersions")
    if not isinstance(versions, dict):
        raise TaskDomainError("缺少脑图版本", code="MAP_REVISION_REQUIRED", status=409)
    from .task_document_workspace import locked_document
    source_write = action not in {"reference", "copy", "delete-task"}
    document = locked_document(request, payload.get("mapId"), payload.get("mapContext"), workspace,
        write=source_write)
    from .task_document_undo import recording, capture_task
    undo_state = recording.get()
    if undo_state is not None:
        if source_write:
            undo_state["permissionMaps"].append(str(document.pk))
        elif action == "delete-task":
            undo_state.setdefault("readPermissionMaps", []).append(str(document.pk))
    require_access(request, document, workspace, write=source_write)
    _check_revision(document, versions)
    tasks = task_map(document, lock=True)
    selected = payload.get("nodeIds", [])
    if not isinstance(selected, list) or any(not isinstance(value, str) for value in selected):
        raise TaskDomainError("节点选择无效", code="INVALID_MAP_SELECTION")
    data = deepcopy(document.document)
    by_id = graph.index(data)
    expected_nodes = payload.get("nodeVersions", {})
    if not isinstance(expected_nodes, dict):
        raise graph.DocumentError("节点版本格式无效")
    for key, version in expected_nodes.items():
        if key not in by_id or type(version) is not int or by_id[key].get("version", 1) != version:
            raise TaskDomainError("节点已发生变化，请核对后重试", code="MAP_NODE_VERSION_CONFLICT", status=409)
    result, touched = {}, {}
    actor = request_actor_id(request)
    if "targetId" in payload and payload["targetId"] is not None and not isinstance(payload["targetId"], str):
        raise TaskDomainError("节点目标无效", code="INVALID_MAP_COMMAND")
    target_id = payload.get("targetId") or data["rootId"]
    placement = payload.get("placement", "inside")
    if not isinstance(target_id, str) or placement not in ("inside", "before", "after"):
        raise TaskDomainError("节点目标或位置无效", code="INVALID_MAP_COMMAND")
    if action in {"create", "create-references", "move", "group"}:
        _require_nodes(request, document, [target_id], tasks, workspace)
    if action == "edit-structure":
        from .task_document_edits import apply
        # Work on an ephemeral document: undo and _write must see the original.
        preview = deepcopy(document)
        data = apply(request, preview, payload.get("edits"), tasks, workspace)
    elif action == "create-references":
        values = payload.get("taskIds")
        if not isinstance(values, list) or not values or len(values) > 1000 or any(
                not isinstance(key, str) or not key.isascii() or not key.isdigit() or len(key) > 19
                or not 0 < int(key) < 2**63 for key in values):
            raise graph.DocumentError("任务编号列表无效")
        referenced = {str(task.pk): task for task in api._task_queryset(include_legacy_structure=False).filter(pk__in=values, is_task=True)}
        for key in values:
            task = referenced.get(key)
            if not task or not can_view_task(request, task, workspace):
                raise TaskDomainError("无权引用此任务", code="MAP_TASK_FORBIDDEN", status=403)
            if key in payload.get("taskVersions", {}):
                _check_task_version(task, payload["taskVersions"])
        rows = [{"id": graph.node_id(), "parentId": "", "type": "reference", "taskId": key, "version": 1}
                for key in dict.fromkeys(values)]
        data = graph.insert(data, rows, target_id=target_id, placement=placement)
        result["nodeIds"] = [row["id"] for row in rows]
    elif action == "create":
        kind = payload.get("type", "text")
        row = {"id": graph.node_id(), "parentId": "", "type": kind, "version": 1}
        if kind == "text":
            if not isinstance(payload.get("text"), str):
                raise graph.DocumentError("请填写文本内容")
            row["text"] = payload["text"]
        elif kind == "task":
            task = _create_task(request, document, payload.get("task", {}), employees, departments, workspace)
            row["taskId"] = str(task.pk)
            _bind(task, document, row["id"], creation=True)
            result["taskId"] = str(task.pk)
        elif kind == "reference":
            task_id = str(payload.get("taskId") or "")
            if not task_id.isascii() or not task_id.isdigit() or len(task_id) > 19 or not 0 < int(task_id) < 2**63:
                raise graph.DocumentError("任务编号无效")
            task = api._task_queryset(include_legacy_structure=False).filter(pk=task_id, is_task=True).first()
            if not task or not can_view_task(request, task, workspace):
                raise TaskDomainError("无权引用此任务", code="MAP_TASK_FORBIDDEN", status=403)
            row["taskId"] = str(task.pk)
        else:
            raise graph.DocumentError("节点类型无效")
        data = graph.insert(data, [row], target_id=target_id, placement=placement)
        result["nodeIds"] = [row["id"]]
    elif action == "rename":
        if len(selected) != 1 or selected[0] not in by_id:
            raise graph.DocumentError("请选择一个文本节点")
        row = by_id[selected[0]]
        if row["type"] != "text" or not isinstance(payload.get("text"), str):
            raise graph.DocumentError("任务标题须通过任务接口修改")
        if row["id"] == data["rootId"]:
            raise graph.DocumentError("根名称通过视图设置修改")
        row.update(text=payload["text"], version=row.get("version", 1) + 1)
    elif action == "move":
        _require_nodes(request, document, selected, tasks, workspace, descendants=True)
        data = graph.move(data, selected, target_id=target_id, placement=placement)
    elif action in {"reference", "copy", "transfer"}:
        _require_nodes(request, document, selected, tasks, workspace,
            descendants=action == "transfer" or payload.get("recursive", True) is not False)
        destination_id = payload.get("destinationMapId", str(document.pk))
        destination = document if str(destination_id) == str(document.pk) else locked_document(
            request, destination_id, payload.get("destinationContext"), workspace, write=True)
        require_access(request, destination, workspace, write=True)
        if undo_state is not None:
            undo_state["permissionMaps"].append(str(destination.pk))
        _check_revision(destination, versions)
        destination_tasks = tasks if destination is document else task_map(destination, lock=True)
        _require_nodes(request, destination, [target_id], destination_tasks, workspace)
        if action == "transfer":
            require_access(request, document, workspace, write=True)
            personal_kinds = {"tree", "daily", "collection", "memo", "pool"}
            same_work_plan = (document.scope == destination.scope == "person"
                and document.owner_user_id == destination.owner_user_id
                and not document.view_id and not destination.view_id
                and document.kind in personal_kinds and destination.kind in personal_kinds)
            if destination.pk != document.pk and not same_work_plan:
                raise TaskDomainError("跨视图拖动请新建引用，原位置保持", code="CROSS_VIEW_REFERENCE_REQUIRED")
            if destination is document:
                data = graph.move(data, selected, target_id=target_id, placement=placement)
            else:
                roots = graph.selected_roots(data, selected)
                ids = graph.descendants(data, roots)
                if data["rootId"] in ids:
                    raise graph.DocumentError("不能移动固定根")
                rows = [deepcopy(row) for row in data["nodes"] if row["id"] in ids]
                occupied = set(graph.index(destination.document))
                mapping = {row["id"]: graph.node_id() if row["id"] in occupied else row["id"] for row in rows}
                for row in rows:
                    old_id = row["id"]
                    row.update(id=mapping[old_id], parentId=mapping.get(row["parentId"], ""),
                        version=row.get("version", 1) + 1)
                    if row["type"] == "task":
                        task = tasks[row["taskId"]]
                        if str(task.original_document_id) != str(document.pk) or task.original_document_node_id != old_id:
                            raise graph.DocumentError("任务本体位置不一致")
                        _bind(task, destination, row["id"])
                changed = graph.insert(destination.document, rows, target_id=target_id, placement=placement)
                data = graph.remove(data, roots, subtree=True)
                result["nodeIds"] = [mapping[key] for key in roots]
                touched[str(destination.pk)] = (destination, changed)
        else:
            if action == "copy" and destination.kind == "daily":
                api.todo_timeline.require_task_creation_date(destination.effective_date)
            def duplicate(task_id):
                _check_task_version(tasks[task_id], payload.get("taskVersions", {}))
                new_id = api._independent_task_copy(tasks[task_id], request, stored_files,
                    personal_work_owner_id=api._personal_work_creation_owner(destination.namespace), destination_scope=destination.scope,
                    destination_department_id=destination.department_id)
                return new_id
            rows = graph.copy_branch(data, selected, recursive=payload.get("recursive", True) is not False,
                copy_task=duplicate if action == "copy" else None)
            changed = graph.insert(destination.document, rows, target_id=target_id, placement=placement)
            for row in rows:
                if row["type"] == "task":
                    _bind(TaskItem.objects.get(pk=row["taskId"]), destination, row["id"], creation=True)
            result["nodeIds"] = [row["id"] for row in rows]
            if destination is document:
                data = changed
            else:
                touched[str(destination.pk)] = (destination, changed)
    elif action == "remove":
        graph.selected_roots(data, selected)
        if any(by_id[key]["type"] == "task" for key in selected):
            raise graph.DocumentError("本体不能只移除位置，请使用删除任务")
        data = graph.remove(data, selected)
    elif action in {"delete", "delete-task", "convert"}:
        _require_nodes(request, document, selected, tasks, workspace)
        if data["rootId"] in selected:
            raise graph.DocumentError("不能删除或转换固定根")
        destination_type = payload.get("type")
        if action == "convert" and destination_type not in {"task", "text"}:
            raise graph.DocumentError("转换目标类型无效")
        # Original conversions/deletions win over references selected in the
        # same operation, independent of the selection order.
        if action == "delete-task":
            requested_id = payload.get("taskId")
            if (not isinstance(requested_id, str) or len(selected) != 1
                    or by_id[selected[0]].get("taskId") != requested_id):
                raise TaskDomainError("删除位置与任务不一致，请刷新脑图", code="MAP_POSITION_REQUIRED", status=409)
            global_ids = {requested_id}
            action = "delete"
        else:
            global_ids = {by_id[key]["taskId"] for key in selected if by_id[key]["type"] == "task"
                and (action == "delete" or destination_type == "text")}
        for task_id in global_ids:
            task = tasks[task_id]
            if not can_delete_task(request, task, workspace):
                raise TaskDomainError("只有创建人可以删除任务或转换本体", code="TASK_DELETE_FORBIDDEN", status=403)
            _check_task_version(task, payload.get("taskVersions", {}))
        if global_ids:
            result["deletedTaskIds"] = sorted(global_ids)
            affected_query = TaskMindMapDocument.objects.filter(deleted_at=None)
            if connection.vendor == "postgresql":
                affected_query = affected_query.filter(Q(pk=document.pk) | Q(task_ids__has_any_keys=list(global_ids)))
            affected_documents = list(affected_query.select_for_update().order_by("pk"))
            from .task_document_conversion import AutomaticTextTitles, detach_task_positions
            retired_tasks = {key: tasks[key] for key in global_ids}
            title_policy = AutomaticTextTitles(request, affected_documents, retired_tasks.values())
            preserved_references = {row["id"] for row in data["nodes"]
                if row["type"] == "reference" and row.get("taskId") in global_ids}
            for other in affected_documents:
                original = data if other.pk == document.pk else other.document
                if not any(row.get("taskId") in global_ids for row in original["nodes"]):
                    continue
                def title_for(row, task):
                    # Only explicit conversion exports a title. Deletion must
                    # not expose protected titles to new plain-text readers.
                    explicit = action == "convert" and other.pk == document.pk and row["id"] in selected
                    return task.content if explicit else title_policy.title(other, task)

                changed = detach_task_positions(original, retired_tasks, title_for,
                    remove_originals=action == "delete")
                if other.pk == document.pk:
                    data = changed
                else:
                    touched[str(other.pk)] = (other, changed)
            for task_id in global_ids:
                task = tasks[task_id]
                capture_task(task)
                task.is_deleted = True
                task.version += 1
                task.original_document = None
                task.original_document_node_id = ""
                task.save(update_fields=["is_deleted", "version", "original_document", "original_document_node_id", "updated_at"])
                api.record_history(request, target_type="task", target_id=task.pk, target_name=task.content,
                    action="deleted" if action == "delete" else "converted_to_text", action_label="删除任务" if action == "delete" else "转为文本",
                    summary="删除任务本体，所有引用转为独立文本并保留下级" if action == "delete" else "本体及所有引用转为独立文本，原关联不再恢复")
        remaining = graph.index(data)
        if action == "delete":
            # A selected reference to a deleted body is also detached, not
            # removed (including deleteTask initiated from a reference).
            preserved = preserved_references if global_ids else set()
            data = graph.remove(data, [key for key in selected if key in remaining and key not in preserved])
        else:
            detached = set()
            for key in selected:
                row = remaining.get(key)
                if not row or row["type"] == destination_type:
                    continue
                if destination_type == "text":
                    row.update(type="text", text=tasks[row.pop("taskId")].content,
                        version=row.get("version", 1) + 1)
                    detached.add(key)
                elif row["type"] == "text":
                    task = _create_task(request, document, {"content": row["text"]}, employees, departments, workspace)
                    row.pop("text")
                    if "meta" in row:
                        row["meta"].pop(graph.DETACHED_TEXT_BYTES, None)
                        if not row["meta"]:
                            row.pop("meta")
                    row.update(type="task", taskId=str(task.pk), version=row.get("version", 1) + 1)
                    _bind(task, document, key, creation=True)
                # A reference already is a business task; converting its display
                # to task must never silently create a second original.
            graph.preserve_detached_text_capacity(data, detached)
    elif action == "group":
        roots = _require_nodes(request, document, selected, tasks, workspace)
        if not roots or len({by_id[key]["parentId"] for key in roots}) != 1 or data["rootId"] in roots:
            raise graph.DocumentError("只能为同级节点新增父级")
        row = {"id": graph.node_id(), "parentId": "", "type": payload.get("type", "text"), "version": 1}
        if row["type"] == "text" and isinstance(payload.get("text"), str):
            row["text"] = payload["text"]
        elif row["type"] == "task":
            task = _create_task(request, document, payload.get("task", {}), employees, departments, workspace)
            row["taskId"] = str(task.pk)
            _bind(task, document, row["id"], creation=True)
        else:
            raise graph.DocumentError("新增父级类型无效")
        data = graph.insert(data, [row], target_id=roots[0], placement="before")
        for child in data["nodes"]:
            if child["id"] in roots:
                child.update(parentId=row["id"], version=child.get("version", 1) + 1)
        result["nodeIds"] = [row["id"]]
    else:
        raise TaskDomainError("不支持此脑图操作", code="INVALID_MAP_ACTION")
    if data != document.document:
        touched[str(document.pk)] = (document, data)
    from .task_acceptance_references import planned_document_writes
    with planned_document_writes(touched.values()):
        for row, changed in touched.values():
            removed = set(graph.index(row.document)) - set(graph.index(changed))
            if removed:
                result.setdefault("removedNodeIds", []).extend(f"map:{row.pk}:{key}" for key in sorted(removed))
            _write(row, changed, actor)
    result["mapVersions"] = {key: row.revision for key, (row, _) in touched.items()}
    result["mapId"] = str(destination.pk) if action in {"reference", "copy", "transfer"} else str(document.pk)
    result.setdefault("nodeIds", selected)
    return result
