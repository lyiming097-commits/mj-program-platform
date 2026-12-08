"""Version-bound undo snapshots, separate from the authoritative documents."""
from contextvars import ContextVar
from copy import deepcopy
import uuid

from django.db import connection, transaction
from django.utils import timezone

from .models import TaskItem, TaskMindMapDocument, TaskMindMapOperation, TaskWorkspace
from .task_permissions import TaskDomainError, request_user_id, request_actor_id


recording = ContextVar("task_document_recording", default=None)


def task_state(task):
    return {"is_deleted": task.is_deleted, "version": task.version,
        "original_document_id": str(task.original_document_id) if task.original_document_id else None,
        "original_document_node_id": task.original_document_node_id}


def capture_task(task, *, created=False):
    state = recording.get()
    if state is not None:
        state["tasks"].setdefault(str(task.pk), {"before": None if created else task_state(task)})


def capture_document(document):
    state = recording.get()
    if state is not None:
        state["maps"].setdefault(str(document.pk), {
            "before": deepcopy(document.document), "beforeVersion": document.revision,
        })


def finish(state):
    for document in TaskMindMapDocument.objects.filter(pk__in=state["maps"]):
        state["maps"][str(document.pk)]["afterVersion"] = document.revision
    for task in TaskItem.objects.filter(pk__in=state["tasks"]):
        state["tasks"][str(task.pk)]["after"] = task_state(task)
    return state


def _continuations(payload):
    values = payload.get("continuationTokens", [])
    if not isinstance(values, list) or len(values) > 6:
        raise TaskDomainError("撤销历史参数无效", code="UNDO_TOKEN_INVALID")
    result = []
    for value in values:
        try:
            if not isinstance(value, str) or not value.startswith("map:"):
                raise ValueError
            result.append(uuid.UUID(value[4:]))
        except (ValueError, TypeError):
            raise TaskDomainError("撤销历史参数无效", code="UNDO_TOKEN_INVALID") from None
    return result


def _rebase_continuations(request, operation_ids, reverted_state, documents, tasks):
    """Advance only an exact adjacent revision, never forgive another write.

    Undo writes a new monotonically increasing revision. An earlier operation
    which ended at this operation's starting revision can now be undone too.
    The same rule links inverse receipts during redo, without restoring stale
    versions or trusting a client-provided snapshot.
    """
    for receipt in TaskMindMapOperation.objects.select_for_update().filter(
            operation_id__in=operation_ids, user_id=request_user_id(request),
            actor_id=request_actor_id(request), undone_at=None):
        state = receipt.undo_state
        if not isinstance(state, dict):
            continue
        changed = False
        for key, snapshot in state.get("maps", {}).items():
            reverted = reverted_state["maps"].get(key, {})
            if key in documents and snapshot.get("afterVersion") == reverted.get("beforeVersion", -1):
                snapshot["afterVersion"] = documents[key].revision
                changed = True
        for key, snapshot in state.get("tasks", {}).items():
            reverted = reverted_state["tasks"].get(key, {})
            if key in tasks and reverted.get("before") is not None and snapshot.get("after") == reverted["before"]:
                snapshot["after"] = task_state(tasks[key])
                changed = True
        if changed:
            receipt.save(update_fields=["undo_state"])


def undo(request, payload):
    from . import task_views as api
    from .task_document_service import require_access, _write, _record_structure_history
    try:
        operation_id = uuid.UUID(str(payload.get("token", "")).removeprefix("map:"))
    except (TypeError, ValueError):
        raise TaskDomainError("撤销凭证无效", code="UNDO_TOKEN_INVALID") from None
    continuations = _continuations(payload)
    _, _, org_revision = api._preflight_directory_mutation(request, payload, node_transfer=True)
    with transaction.atomic():
        workspace = TaskWorkspace.objects.select_for_update().get(pk=api.get_or_create_workspace(request).pk)
        api._refresh_directory_mutation(request, {**payload, "orgRevision": org_revision}, org_revision)
        receipt = TaskMindMapOperation.objects.select_for_update().filter(operation_id=operation_id,
            user_id=request_user_id(request), actor_id=request_actor_id(request)).first()
        if not receipt or not receipt.undo_state:
            raise TaskDomainError("这次操作不能撤销", code="UNDO_FORBIDDEN", status=403)
        if receipt.undone_at:
            return {"ok": True, "replayed": True, **receipt.undo_state.get("inverseResult", {}),
                "revision": str(workspace.revision), "orgRevision": org_revision}
        state = receipt.undo_state
        documents = {str(doc.pk): doc for doc in TaskMindMapDocument.objects.select_for_update().filter(
            pk__in=state["maps"], deleted_at=None).order_by("pk")}
        if set(documents) != set(state["maps"]):
            raise TaskDomainError("脑图已被删除，不能撤销", code="UNDO_STATE_CONFLICT", status=409)
        for key, document in documents.items():
            if document.revision != state["maps"][key]["afterVersion"]:
                raise TaskDomainError("脑图已有后续修改，不能覆盖撤销", code="UNDO_STATE_CONFLICT", status=409)
        for key in state.get("permissionMaps", []):
            if key in documents:
                require_access(request, documents[key], workspace, write=True)
        for key in state.get("readPermissionMaps", []):
            if key in documents:
                require_access(request, documents[key], workspace)
        restored_task_ids = {row["taskId"] for snapshot in state["maps"].values()
            for row in snapshot["before"]["nodes"] if row["type"] != "text"}
        tasks = {str(task.pk): task for task in TaskItem.objects.select_for_update().filter(
            pk__in=set(state["tasks"]) | restored_task_ids).order_by("pk")}
        for key, snapshot in state["tasks"].items():
            task = tasks.get(key)
            if task is None or task_state(task) != snapshot["after"]:
                raise TaskDomainError("任务已有后续修改，不能撤销", code="UNDO_STATE_CONFLICT", status=409)
            # Global lifecycle undo still belongs to the creator. Moving an
            # existing reference/original only requires containing-map rights.
            before = snapshot["before"]
            if (before is None or before["is_deleted"] != snapshot["after"]["is_deleted"]) and task.created_by_user_id != request_user_id(request):
                raise TaskDomainError("只有创建人可以恢复或撤销创建任务", code="UNDO_FORBIDDEN", status=403)
        # Removing a reference does not change the task row. Its later global
        # deletion can therefore leave the map revision untouched. Check the
        # state after this undo, including tasks this same undo will restore.
        for key in restored_task_ids:
            task = tasks.get(key)
            snapshot = state["tasks"].get(key)
            deleted = (snapshot["before"] is None or snapshot["before"]["is_deleted"]) if snapshot else (
                task is None or task.is_deleted)
            if task is None or not task.is_task or deleted:
                raise TaskDomainError("关联任务已被删除，不能恢复旧位置", code="UNDO_STATE_CONFLICT", status=409)
        # Map ownership does not grant access to a referenced task. A removed
        # reference may outlive its source ACL in this receipt; restoring it
        # must satisfy the same current content permission as a new reference.
        # Existing masked positions do not prevent unrelated layout undo.
        checked = set()
        for key, document in documents.items():
            current = {row["id"]: row for row in document.document["nodes"]}
            for row in state["maps"][key]["before"]["nodes"]:
                task_id = row.get("taskId")
                old = current.get(row["id"], {})
                if (not task_id or task_id in checked
                        or (old.get("type") in {"task", "reference"} and old.get("taskId") == task_id)):
                    continue
                checked.add(task_id)
                task = tasks[task_id]
                # A creator restoring this task's own deletion was checked
                # above; its live ACL becomes usable only after restoration.
                if task.is_deleted and task_id in state["tasks"]:
                    continue
                if not api.can_view_task(request, task, workspace):
                    raise TaskDomainError("已无权查看关联任务，不能恢复旧引用", code="UNDO_FORBIDDEN", status=403)
        created_ids = {key for key, snapshot in state["tasks"].items()
            if snapshot["before"] is None or snapshot["before"]["is_deleted"]}
        if created_ids:
            # A later reference in a different map does not increment the task
            # version. Retiring the newly created body would leave that later
            # position dangling, so it is a conflicting subsequent edit too.
            later_maps = TaskMindMapDocument.objects.filter(deleted_at=None).exclude(pk__in=state["maps"])
            if connection.vendor == "postgresql":
                later_maps = later_maps.filter(task_ids__has_any_keys=list(created_ids))
            if any(row.get("taskId") in created_ids for data in later_maps.values_list("document", flat=True)
                    for row in data["nodes"]):
                raise TaskDomainError("任务已有新增引用，不能撤销创建", code="UNDO_STATE_CONFLICT", status=409)
        inverse = {"maps": {key: {"before": deepcopy(document.document), "beforeVersion": document.revision}
            for key, document in documents.items()},
            "tasks": {key: {"before": task_state(tasks[key])} for key in state["tasks"]},
            "permissionMaps": list(state.get("permissionMaps", [])),
            "readPermissionMaps": list(state.get("readPermissionMaps", [])),
            "isRedo": not state.get("isRedo", False)}
        for key in state["tasks"]:
            task = tasks[key]
            before = state["tasks"][key]["before"] or {"is_deleted": True,
                "original_document_id": None, "original_document_node_id": ""}
            task.version += 1
            for field in ("is_deleted", "original_document_id", "original_document_node_id"):
                setattr(task, field, before[field])
            task.save(update_fields=["is_deleted", "original_document", "original_document_node_id", "version", "updated_at"])
        audit_state = {"maps": {key: {"before": deepcopy(document.document)} for key, document in documents.items()}}
        restored_documents = []
        for key, document in documents.items():
            restored = deepcopy(state["maps"][key]["before"])
            # Recreated positions use a higher version than any prior snapshot.
            current = {row["id"]: row for row in document.document["nodes"]}
            for row in restored["nodes"]:
                row["version"] = max(row.get("version", 1), current.get(row["id"], {}).get("version", 0)) + 1
            restored_documents.append((document, restored))
        from .task_acceptance_references import planned_document_writes
        with planned_document_writes(restored_documents):
            for document, restored in restored_documents:
                _write(document, restored, request_actor_id(request))
        _record_structure_history(request, audit_state, receipt.operation_id,
            is_undo=not state.get("isRedo", False), is_redo=state.get("isRedo", False))
        finish(inverse)
        inverse_id = uuid.uuid4()
        TaskMindMapOperation.objects.create(operation_id=inverse_id, user_id=request_user_id(request),
            actor_id=request_actor_id(request), fingerprint="inverse:" + str(receipt.operation_id),
            result={}, undo_state=inverse)
        _rebase_continuations(request, continuations, state, documents, tasks)
        receipt.undone_at = timezone.now()
        revision = api.bump_workspace_revision(workspace, actor_id=request_actor_id(request))
        result = {"ok": True, "revision": revision, "orgRevision": org_revision,
            "inverse": {"token": "map:" + str(inverse_id), "label": "脑图操作", "revision": revision},
            "mapVersions": {key: doc.revision for key, doc in documents.items()}}
        receipt.undo_state["inverseResult"] = result
        receipt.save(update_fields=["undone_at", "undo_state"])
        return result
