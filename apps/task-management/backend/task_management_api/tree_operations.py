"""Idempotent transport for existing tree commands, without relaxing their ACLs."""
import copy
import hashlib
import json
import re
import uuid

from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from .models import TaskTreeOperationReceipt


def _resolve(route, payload):
    from . import task_views as api
    from .todo_node_actions import todo_node_actions

    if route == "task-pool" and payload.get("action") in ("arrange", "return", "classify"):
        from .task_pool import task_pool
        return task_pool, "POST", {}
    if route == "tree-nodes/batch-transfer":
        return api.tree_nodes_batch_transfer, "POST", {}
    if route == "todo-timeline/nodes/move":
        return api.todo_timeline_nodes_move, "POST", {}
    if route == "todo-timeline/nodes/actions" and payload.get("action") in ("copy", "reference"):
        return todo_node_actions, "POST", {}
    if route == "task-nodes" and payload.get("sourceNodeId"):
        return api.task_nodes_collection, "POST", {}
    match = re.fullmatch(r"task-nodes/(\d+)/move", route)
    if match:
        return api.task_node_move, "POST", {"node_id": int(match[1])}
    match = re.fullmatch(r"department-trees/(\d+)/layout", route)
    if match:
        return api.department_tree_layout, "PATCH", {"department_id": int(match[1])}
    return None


@csrf_exempt
@require_http_methods(["POST"])
def tree_operation(request):
    from . import task_views as api

    user_id, actor_id = api.request_user_id(request), api.request_actor_id(request)
    if not user_id:
        return api._error("请先登录", status=401, code="USER_REQUIRED")
    body = api._body(request)
    if not isinstance(body, dict) or not isinstance(body.get("payload"), dict):
        return api._error("操作内容格式错误", status=400, code="INVALID_TREE_OPERATION")
    try:
        operation_id = uuid.UUID(str(body.get("operationId", "")))
    except ValueError:
        return api._error("操作编号无效", status=400, code="INVALID_TREE_OPERATION")
    route, payload = str(body.get("route", "")), body["payload"]
    if route == "task-maps":
        from .task_document_views import operations
        forwarded = copy.copy(request)
        forwarded._body = json.dumps({**payload, "operationId": str(operation_id)}, ensure_ascii=False).encode()
        return operations(forwarded)
    from .task_document_workspace import enabled
    if enabled() and not route.startswith("department-trees/"):
        return api._error("任务脑图已升级，请重新打开页面后再操作", status=409, code="DOCUMENT_CLIENT_REQUIRED")
    handler = _resolve(route, payload)
    if handler is None:
        return api._error("此操作不支持排队保存", status=400, code="INVALID_TREE_OPERATION")
    fingerprint = hashlib.sha256(json.dumps([route, payload], sort_keys=True,
        ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
    # The receipt and domain mutation commit together. Concurrent retries wait
    # on the unique key; failed commands roll back the receipt and all writes.
    # Receipts contain no response/task data and must not be TTL-deleted.
    forwarded = copy.copy(request)
    forwarded._body = json.dumps(payload, ensure_ascii=False).encode()
    try:
        return _execute(request, forwarded, handler, user_id, actor_id, operation_id, fingerprint)
    finally:
        # The existing copy decorator cleans up before this outer transaction
        # commits. Repeat after commit/rollback so a failed receipt commit also
        # removes staged files whose attachment rows have been rolled back.
        prepared = getattr(forwarded, "_task_copy_files", None)
        if prepared is not None:
            prepared.cleanup()


def _execute(request, forwarded, handler, user_id, actor_id, operation_id, fingerprint):
    from . import task_views as api
    with transaction.atomic():
        receipt, created = TaskTreeOperationReceipt.objects.get_or_create(
            user_id=user_id, actor_id=actor_id, operation_id=operation_id,
            defaults={"fingerprint": fingerprint})
        if not created:
            if receipt.fingerprint != fingerprint:
                return api._error("同一操作编号的内容不一致，请重新核对", status=409,
                    code="TREE_OPERATION_REUSED")
            return JsonResponse({"ok": True, "replayed": True, "operationId": str(operation_id)})
        view, forwarded.method, kwargs = handler
        response = view(forwarded, **kwargs)
        if not 200 <= response.status_code < 300:
            transaction.set_rollback(True)
        return response
