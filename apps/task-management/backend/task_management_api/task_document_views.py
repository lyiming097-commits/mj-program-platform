"""Document and batched task-summary API. Task details keep their existing API."""
from copy import deepcopy

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from . import task_document as graph
from . import task_document_service as service
from .models import TaskMindMapDocument
from .task_permissions import (TaskDomainError, can_delete_task, can_edit_task, can_view_task,
    request_user_id, tree_permission_level)


def projection(request, document, workspace, *, summaries=True, task_items=None,
        active_node_ids=None, structural_read_only=False):
    from . import task_views as api
    from .task_process_reads import prime_read_summaries
    level = service.require_access(request, document, workspace)
    tasks = service.task_map(document) if task_items is None else {
        key: task_items[key] for key in graph.task_ids(document.document) if key in task_items}
    readable = {key for key, task in tasks.items() if can_view_task(request, task, workspace)}
    source = graph.index(document.document)
    visible = {row["id"] for row in source.values() if (
        row["type"] == "text" and level != "partial") or row.get("taskId") in readable}
    if active_node_ids is not None:
        visible.intersection_update(active_node_ids)
    from .task_acceptance_references import receiver_position_protection, REFERENCE_REQUIRED_REASON
    if not hasattr(request, "_task_receiver_protection_positions"):
        request._task_receiver_protection_positions = {}
    protected_nodes, protected_branches = receiver_position_protection(document,
        {key: tasks[key] for key in readable}, position_cache=request._task_receiver_protection_positions)
    visible.add(document.document["rootId"])
    # Missing/revoked task nodes only survive as structure when a readable
    # descendant needs them. Their content and capabilities remain redacted.
    for key in list(visible):
        parent = source[key]["parentId"]
        while parent and parent not in visible:
            visible.add(parent)
            parent = source[parent]["parentId"]
    rows, capabilities = [], {}
    for original in document.document["nodes"]:
        if original["id"] not in visible:
            continue
        row = deepcopy(original)
        # Legacy IDs and hidden bookkeeping stay server-side. Structural memo
        # role is required by the existing renderer, not task business content.
        row["meta"] = {key: value for key, value in row.get("meta", {}).items()
                       if key in {"defaultRole", "keepVisible", "keepSubtree", "parentOther"}}
        if not row["meta"]:
            row.pop("meta")
        task = tasks.get(row.get("taskId"))
        redacted = row["type"] != "text" and row.get("taskId") not in readable
        writable = level == "manage" and not redacted and not structural_read_only
        capabilities[row["id"]] = {
            "canEditText": writable and row["type"] == "text" and row["id"] != document.document["rootId"],
            "canEditTask": bool(task and not redacted and can_edit_task(request, task, workspace)),
            "canMoveNode": writable and row["id"] != document.document["rootId"],
            "canCreateNode": writable,
            "canRemoveNode": writable and row["type"] != "task" and row["id"] != document.document["rootId"]
                and row["id"] not in protected_nodes,
            "canConvertNode": writable and row["id"] != document.document["rootId"]
                and row["id"] not in protected_nodes
                and (row["type"] != "task" or bool(task and can_delete_task(request, task, workspace))),
            "removalBlockedReason": REFERENCE_REQUIRED_REASON if row["id"] in protected_nodes else "",
            "canDeleteBranch": writable and row["id"] != document.document["rootId"]
                and row["id"] not in protected_branches,
            "deleteBranchBlockedReason": REFERENCE_REQUIRED_REASON if row["id"] in protected_branches else "",
            "canDeleteTask": bool(task and not redacted and can_delete_task(request, task, workspace)),
            "detailsRedacted": redacted,
        }
        rows.append(row)
    task_items = []
    if summaries:
        allowed_tasks = [tasks[key] for key in readable]
        prime_read_summaries(request, allowed_tasks)
        from .task_document_positions import prime
        prime(request, [task.pk for task in allowed_tasks], workspace, task_items=tasks)
        task_items = [api._serialize_task(task, request, workspace, include_legacy_structure=False,
            direct_view_scopes={"personal" if document.scope == "person" else document.scope}) for task in allowed_tasks]
    return {"id": str(document.pk), "key": document.key, "kind": document.kind,
        "scope": document.scope, "ownerUserId": document.owner_user_id,
        "departmentId": str(document.department_id or ""), "viewId": str(document.view_id or ""),
        "effectiveDate": document.effective_date.isoformat() if document.effective_date else "",
        "revision": document.revision, "canManage": level == "manage" and not structural_read_only,
        "document": {**document.document, "nodes": rows}, "nodeCapabilities": capabilities,
        "tasks": task_items}


def _response(data, *, status=200):
    result = JsonResponse(data, status=status)
    result["Cache-Control"] = "no-store"
    return result


def read_projection(request, document, workspace, *, summaries=True, snapshot=None):
    """A supervised personal plan always uses its owner's read-only view."""
    from . import task_views as api
    service.require_access(request, document, workspace)
    supervised = document.kind in {"daily", "collection", "memo", "pool"} and document.owner_user_id != request_user_id(request)
    if supervised:
        snapshot = snapshot or api._org_snapshot(request, required=True)
        subject = api._personal_work_subject_request(request, document.owner_user_id, snapshot)
    else:
        subject = request
    item = projection(subject, document, workspace, summaries=summaries, structural_read_only=supervised)
    if supervised:
        item = api._personal_work_read_only(item)
        item["canManage"] = False
    return item


def mutation_documents(request, workspace, document_ids):
    """Return only currently authorized maps changed by a business mutation."""
    if not document_ids:
        return {}
    request._task_document_positions = {}
    request._task_receiver_protection_positions = {}
    documents = []
    for document in TaskMindMapDocument.objects.select_related("view", "department").filter(
            pk__in=set(document_ids), deleted_at=None).order_by("pk"):
        try:
            documents.append(read_projection(request, document, workspace))
        except TaskDomainError:
            # A former recipient's private tree must not leak to the sender.
            continue
    return {"documentStorageVersion": workspace.document_storage_version,
        "taskMapDocuments": documents, "mapVersions": {doc["id"]: doc["revision"] for doc in documents},
        "tasks": list({task["id"]: task for doc in documents for task in doc["tasks"]}.values())}


@require_http_methods(["GET"])
def document_item(request, document_id):
    from . import task_views as api
    try:
        snapshot = api._org_snapshot(request, required=True)
        org_revision = snapshot[2]
        workspace = api.get_or_create_workspace(request)
        document = TaskMindMapDocument.objects.select_related("view", "department").get(pk=document_id, deleted_at=None)
        item = read_projection(request, document, workspace,
            summaries=request.GET.get("summaries", "1") != "0", snapshot=snapshot)
        return _response({"ok": True, "revision": str(workspace.revision), "orgRevision": org_revision, "item": item})
    except TaskMindMapDocument.DoesNotExist:
        return api._error("脑图不存在", code="MAP_NOT_FOUND", status=404)
    except TaskDomainError as exc:
        return api._domain_error(exc)
    except api.AuthOrgClientError as exc:
        return api._org_error(exc)


@csrf_exempt
@require_http_methods(["POST"])
def operations(request):
    from . import task_views as api
    payload = api._body(request)
    if payload is None:
        return api._error("请求 JSON 格式错误", code="INVALID_JSON", status=400)
    try:
        result = service.execute(request, payload)
        # Receipts store identities/revisions only. Re-evaluate authorization
        # for response content, including a replay after permissions changed.
        workspace = api.get_or_create_workspace(request)
        request._task_document_positions = {}
        request._task_receiver_protection_positions = {}
        documents = []
        for document in TaskMindMapDocument.objects.filter(pk__in=result.get("mapVersions", {}), deleted_at=None):
            try:
                documents.append(read_projection(request, document, workspace))
            except TaskDomainError:
                continue
        result["taskMapDocuments"] = documents
        result["tasks"] = list({task["id"]: task for doc in documents for task in doc["tasks"]}.values())
        if result.get("taskId"):
            result["item"] = next((task for task in result["tasks"] if task["id"] == result["taskId"]), None)
        if result.get("automaticAcceptances"):
            from .task_acceptance_positions import visible_automatic_acceptance
            visible = {item["id"] for item in result["tasks"]}
            tasks = {str(task.pk): task for task in api._task_queryset().filter(pk__in=visible)}
            result["automaticAcceptances"] = [row for row in result["automaticAcceptances"]
                if row["taskId"] in visible and visible_automatic_acceptance(request,
                    tasks.get(row["taskId"]), row["placement"])]
        if result.get("poolChanged"):
            from .models import TaskPoolState
            from .task_pool import payload_for
            owner = request_user_id(request)
            pool = TaskPoolState.objects.filter(owner_user_id=owner).first() or TaskPoolState(owner_user_id=owner)
            result["pool"] = payload_for(api, request, workspace, pool)
        return _response(result)
    except TaskDomainError as exc:
        return api._domain_error(exc)
    except graph.DocumentError as exc:
        return api._error(str(exc), code="INVALID_MAP_DOCUMENT", status=400)
    except api.AuthOrgClientError as exc:
        return api._org_error(exc)


@csrf_exempt
@require_http_methods(["POST"])
def summaries(request):
    from . import task_views as api
    from .task_process_reads import prime_read_summaries
    payload = api._body(request)
    ids = payload.get("taskIds") if isinstance(payload, dict) else None
    if not isinstance(ids, list) or len(ids) > 1000 or any(
        not isinstance(key, str) or not key.isascii() or not key.isdigit()
        or len(key) > 19 or not 0 < int(key) < 2**63 for key in ids):
        return api._error("任务编号列表无效，每批最多 1000 项", code="INVALID_TASK_IDS", status=400)
    try:
        api._org_snapshot(request, required=True)
        workspace = api.get_or_create_workspace(request)
        tasks = [task for task in api._task_queryset(include_legacy_structure=False).filter(pk__in=set(ids), is_task=True)
                 if can_view_task(request, task, workspace)]
        prime_read_summaries(request, tasks)
        from .task_document_positions import prime
        prime(request, [task.pk for task in tasks], workspace, task_items={str(task.pk): task for task in tasks})
        items = [api._serialize_task(task, request, workspace, include_legacy_structure=False,
            direct_view_scopes={"personal"}) for task in tasks]
        found = {str(task.pk) for task in tasks}
        return _response({"ok": True, "items": items, "unavailableTaskIds": sorted(set(ids) - found)})
    except TaskDomainError as exc:
        return api._domain_error(exc)
    except api.AuthOrgClientError as exc:
        return api._org_error(exc)
