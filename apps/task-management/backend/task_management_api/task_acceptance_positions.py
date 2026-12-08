"""Personal acceptance tree and dates, shared by both acknowledgement paths.

Callers authorize the business operation and hold the workspace/task locks.
The recipient and dates come only from the locked task, never a target supplied
by a client. Returning a private position still requires receiver visibility.
"""
import uuid

from django.utils import timezone

from . import task_document as graph
from .models import TaskMindMapDocument
from .task_permissions import TaskDomainError, request_actor_id, request_user_id


def placement(document, node_id, *, changed):
    return {"mapId": str(document.pk), "nodeIds": [node_id], "changed": changed,
        "mapVersions": {str(document.pk): document.revision},
        "mapContext": {"scope": document.scope, "kind": document.kind,
            "ownerUserId": document.owner_user_id, "departmentId": str(document.department_id or ""),
            "effectiveDate": document.effective_date.isoformat() if document.effective_date else ""}}


def personal_collection_position(task, owner, actor):
    """Keep one permanent receipt without moving an existing arranged node.

    Callers hold the workspace/task locks and authorize the receiving owner.
    Daily plans never substitute for this collection occurrence.
    """
    from .task_document_service import document_key, _write
    from .task_document_workspace import NAMESPACE
    key = document_key("person", None, owner, kind="collection")
    document, _ = TaskMindMapDocument.objects.select_for_update().get_or_create(key=key, defaults={
        "id": uuid.uuid5(NAMESPACE, key), "scope": "person", "kind": "collection", "owner_user_id": owner,
        "document": graph.new_document("全部任务")})
    if document.deleted_at:
        raise TaskDomainError("接收方任务视图已不可用", code="RECEIVER_MAP_UNAVAILABLE", status=409)
    node = next((node for node in document.document["nodes"] if node.get("type") in {"task", "reference"}
        and node.get("taskId") == str(task.pk)), None)
    if node:
        return placement(document, node["id"], changed=False)
    row = {"id": graph.node_id(), "parentId": "", "type": "reference", "taskId": str(task.pk), "version": 1}
    _write(document, graph.insert(document.document, [row], target_id=document.document["rootId"]), actor)
    return placement(document, row["id"], changed=True)


def personal_positions(task, owner, actor, *, include_start=True):
    from .task_document_service import document_key, _write
    from .task_document_workspace import NAMESPACE
    collection = personal_collection_position(task, owner, actor)
    today = timezone.localdate()
    dates = dict.fromkeys([today, task.start_date] if include_start and task.start_date else [today])
    positions = []
    for day in dates:
        key = document_key("person", None, owner, kind="daily", day=day)
        document, _ = TaskMindMapDocument.objects.select_for_update().get_or_create(key=key, defaults={
            "id": uuid.uuid5(NAMESPACE, key), "scope": "person", "kind": "daily", "owner_user_id": owner,
            "effective_date": day, "document": graph.new_document("我的工作计划")})
        if document.deleted_at:
            raise TaskDomainError("接收方任务视图已不可用", code="RECEIVER_MAP_UNAVAILABLE", status=409)
        node = next((node for node in document.document["nodes"] if node.get("type") in {"task", "reference"}
            and node.get("taskId") == str(task.pk)), None)
        historical = day.isoformat() if day < today else ""
        if node:
            if historical and node.get("meta", {}).get("acceptanceHistoricalStart") != historical:
                updated = {**node, "meta": {**node.get("meta", {}), "acceptanceHistoricalStart": historical}}
                _write(document, {**document.document, "nodes": [
                    updated if row is node else row for row in document.document["nodes"]]}, actor)
            positions.append(placement(document, node["id"], changed=False))
            continue
        row = {"id": graph.node_id(), "parentId": "", "type": "reference", "taskId": str(task.pk), "version": 1}
        meta = {}
        if historical:
            meta["acceptanceHistoricalStart"] = historical
        elif day != today:
            meta["acceptanceStartEntry"] = day.isoformat()
        elif task.start_date and task.start_date > today:
            meta["acceptanceScheduledStart"] = task.start_date.isoformat()
        if meta:
            row["meta"] = meta
        _write(document, graph.insert(document.document, [row], target_id=document.document["rootId"]), actor)
        positions.append(placement(document, row["id"], changed=True))
    return {**positions[0], "mapVersions": {key: version for item in [collection, *positions]
        for key, version in item["mapVersions"].items()}}


def complete_automatic_acceptance(request, task, workspace):
    """Finish an automatic transition once, inside its authorized write."""
    from .task_acceptance import is_self_assignment
    if (not task.__dict__.pop("_automatic_acceptance_changed", False)
            or workspace.document_storage_version < 1 or task.record_origin != "local" or task.is_deleted
            or task.workflow_stage != "processing" or task.acceptance_state != "accepted"
            or not is_self_assignment(task, user_id=task.assignee_user_id,
                department_id=task.assignee_department_id, is_task=task.is_task)):
        return None
    return personal_positions(task, task.assignee_user_id, request_actor_id(request))


def visible_automatic_acceptance(request, task, value):
    if (not value or not task or task.is_deleted or task.acceptance_state != "accepted"
            or task.assignee_department_id or task.assignee_user_id != request_user_id(request)
            or value.get("mapContext", {}).get("ownerUserId") != request_user_id(request)):
        return None
    document = TaskMindMapDocument.objects.filter(pk=value["mapId"], deleted_at=None).first()
    if not document or not any(node.get("id") in value["nodeIds"] and node.get("type") in {"task", "reference"}
            and node.get("taskId") == str(task.pk) for node in document.document.get("nodes", [])):
        return None
    return value
