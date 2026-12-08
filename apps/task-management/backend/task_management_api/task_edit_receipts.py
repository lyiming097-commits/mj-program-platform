"""Recover committed task edits without retaining content or obsolete authority."""
import hashlib
import json
import uuid

from .models import TaskMindMapOperation
from .task_permissions import TaskDomainError, request_actor_id, request_user_id


# These describe the write's identity and concurrency context, not task content.
# Reassignment authorization and retry fingerprints must agree on this boundary.
TASK_EDIT_CONTEXT_FIELDS = frozenset({
    "operationId", "revision", "version", "orgRevision",
    "documentStorageVersion", "mapVersions", "taskVersions",
})


def edit_identity(request, task_id, payload):
    raw = payload.get("operationId")
    if raw is None:
        return None
    operation_id = parse_operation_id(raw)
    user, actor = request_user_id(request), request_actor_id(request)
    if not user:
        raise TaskDomainError("请先登录", code="USER_REQUIRED", status=401)
    # Directory/version checks may be refreshed after a definitive conflict.
    # The same operation still names exactly one task and one business edit.
    content = {key: value for key, value in payload.items() if key not in TASK_EDIT_CONTEXT_FIELDS}
    fingerprint = hashlib.sha256(json.dumps(["task-edit", str(task_id), content],
        sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
    return {"operation_id": operation_id, "user_id": user, "actor_id": actor,
        "fingerprint": fingerprint}


def parse_operation_id(value):
    try:
        if not isinstance(value, str):
            raise ValueError
        return uuid.UUID(value)
    except (ValueError, TypeError, AttributeError):
        raise TaskDomainError("任务保存操作编号无效", code="INVALID_TASK_EDIT_OPERATION") from None


def existing(identity):
    if identity is None:
        return None
    row = TaskMindMapOperation.objects.filter(**{key: identity[key]
        for key in ("operation_id", "user_id", "actor_id")}).first()
    if row and (row.fingerprint != identity["fingerprint"] or row.result.get("kind") != "task-edit"):
        raise TaskDomainError("同一保存操作编号的内容不一致，请重新核对", code="TASK_EDIT_OPERATION_REUSED", status=409)
    return row


def record(identity, task, changed_documents, *, automatic_placement=None):
    if identity is None:
        return None
    return TaskMindMapOperation.objects.create(**identity, result={"kind": "task-edit",
        "taskId": str(task.pk), "taskVersion": task.version,
        "changedDocumentIds": sorted(map(str, changed_documents)), "automaticPlacement": automatic_placement})


def receipt_payload(receipt):
    return {"operationId": str(receipt.operation_id), "taskId": receipt.result["taskId"],
        "version": receipt.result["taskVersion"]}


def response(request, receipt, workspace, *, org_revision):
    from . import task_views as api
    from .task_document_views import mutation_documents
    task_id = receipt.result["taskId"]
    task = api._task_queryset().filter(pk=task_id).first()
    readable = task is not None and api.can_view_task(request, task, workspace)
    item = api._serialize_task(task, request, workspace, include_details=True,
        include_legacy_structure=not api._task_has_node_history(task)) if readable else None
    result = {"ok": True, "changed": True, "replayed": True, "item": item, "task": item,
        "revision": str(workspace.revision), "orgRevision": org_revision,
        "taskMutationReceipt": receipt_payload(receipt)}
    if not readable:
        result["unavailableTaskIds"] = [task_id]
    if readable:
        from .task_acceptance_positions import visible_automatic_acceptance
        placement = visible_automatic_acceptance(request, task, receipt.result.get("automaticPlacement"))
        if placement:
            result["automaticAcceptances"] = [{"taskId": task_id, "placement": placement,
                "receiptId": f"automatic:{task_id}:{receipt.result['taskVersion']}"}]
            result["reloadWorkspace"] = True
    # This rechecks each document and uses its owner's projection for supervised
    # plans. Private map identities and old task data never come from a receipt.
    result.update(mutation_documents(request, workspace, receipt.result["changedDocumentIds"]))
    return result


def recover(request, task_id, raw_operation_id):
    from . import task_views as api
    operation_id = parse_operation_id(raw_operation_id)
    receipt = TaskMindMapOperation.objects.filter(operation_id=operation_id,
        user_id=request_user_id(request), actor_id=request_actor_id(request)).first()
    if not receipt or receipt.result.get("kind") != "task-edit" or receipt.result.get("taskId") != str(task_id):
        raise TaskDomainError("未找到这次任务保存的提交记录", code="TASK_MUTATION_NOT_FOUND", status=404)
    _, _, org_revision = api._org_snapshot(request, required=True)
    return response(request, receipt, api.get_or_create_workspace(request), org_revision=org_revision)
