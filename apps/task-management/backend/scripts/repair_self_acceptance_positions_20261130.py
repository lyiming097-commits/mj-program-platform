"""Supplement today's missing positions for the two already repaired tasks.

Read-only by default; apply only the reviewed digest after backup and rehearsal.
Compatible with the deployed backend. No task fields or historical dates change.
"""
import argparse
from copy import deepcopy
import hashlib
import json
import uuid

from django.db import connection, transaction
from django.utils import timezone

from task_management_api import task_document as graph
from task_management_api.models import TaskHistoryLog, TaskItem, TaskMindMapDocument, TaskMindMapOperation, TaskWorkspace
from task_management_api.task_document_service import _write, document_key
from task_management_api.task_document_workspace import NAMESPACE
from task_management_api.task_permissions import bump_workspace_revision


ACTOR = "self-acceptance-positions-20261130"
OPERATION_ID = "f3cf7898-18cc-4f10-9f88-24ed6d9b702f"
TASK_IDS = (1571, 1688)
OWNER = "01333608525827896521"


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def snapshot(row):
    return {field.attname: getattr(row, field.attname) for field in row._meta.concrete_fields}


def build_plan(workspace, *, lock=False):
    completed = TaskMindMapOperation.objects.filter(operation_id=OPERATION_ID, user_id=ACTOR, actor_id=ACTOR).exists()
    today = timezone.localdate()
    key = document_key("person", None, OWNER, kind="daily", day=today)
    query = TaskItem.objects.filter(pk__in=TASK_IDS).order_by("pk")
    documents = TaskMindMapDocument.objects.filter(key=key)
    if lock:
        query, documents = query.select_for_update(), documents.select_for_update()
    tasks, document = list(query.prefetch_related("assignees")), documents.first()
    if len(tasks) != len(TASK_IDS):
        raise RuntimeError("Expected exactly the two previously repaired tasks")
    for task in tasks:
        if (task.is_deleted or not task.is_task or task.record_origin != "local" or task.origin_scope != "person"
                or task.created_by_user_id != OWNER or task.assignee_user_id != OWNER or task.assignee_department_id
                or task.acceptance_state != "accepted" or task.workflow_stage != "processing"
                or task.pending_action or task.pending_deadline_extension_id or task.pending_leader_intervention_id
                or any(row.user_id != OWNER for row in task.assignees.all())):
            raise RuntimeError("Task is no longer an eligible self-accepted task")
    if document and document.deleted_at:
        raise RuntimeError("Today's plan has been removed; do not recreate it")
    plan = {"completed": completed, "workspaceRevision": workspace.revision, "date": today.isoformat(),
        "tasks": [snapshot(task) for task in tasks], "document": snapshot(document) if document else None,
        "key": key, "mapId": str(document.pk) if document else str(uuid.uuid5(NAMESPACE, key))}
    plan["digest"] = digest(plan)
    return plan


def run(*, expected_digest=""):
    with transaction.atomic():
        applying = bool(expected_digest)
        if not applying and connection.vendor == "postgresql":
            with connection.cursor() as cursor:
                cursor.execute("SET TRANSACTION READ ONLY")
        workspace = (TaskWorkspace.objects.select_for_update() if applying else TaskWorkspace.objects).get()
        if workspace.document_storage_version < 1:
            raise RuntimeError("Document storage is required")
        plan = build_plan(workspace, lock=applying)
        if not applying:
            return plan
        if expected_digest != plan["digest"]:
            raise RuntimeError("Data changed since the reviewed plan; no changes applied")
        if plan["completed"]:
            return {"changed": 0, "alreadyCompleted": True}
        task_hash = digest(list(TaskItem.objects.order_by("pk").values()))
        other_maps = digest(list(TaskMindMapDocument.objects.exclude(pk=plan["mapId"]).order_by("pk").values()))
        document, _ = TaskMindMapDocument.objects.get_or_create(key=plan["key"], defaults={
            "id": plan["mapId"], "scope": "person", "kind": "daily", "owner_user_id": OWNER,
            "effective_date": timezone.localdate(), "document": graph.new_document("我的工作计划")})
        before = deepcopy(document.document)
        rows = [{"id": graph.node_id(), "parentId": "", "type": "reference", "taskId": str(task_id), "version": 1}
            for task_id in TASK_IDS if not any(node.get("taskId") == str(task_id)
                and node.get("type") in {"task", "reference"} for node in before["nodes"])]
        if rows:
            _write(document, graph.insert(before, rows, target_id=before["rootId"]), ACTOR)
            for row in rows:
                TaskHistoryLog.objects.create(target_type="task", target_id=row["taskId"],
                    action="self_acceptance_position_repaired", action_label="自动接收补入当天计划",
                    actor_user_id=ACTOR, actor_name="用户授权的数据修正",
                    summary="补回自动接收时遗漏的当天计划引用，保留任务本体和业务日期",
                    details={"planDigest": plan["digest"], "mapId": str(document.pk), "nodeId": row["id"],
                        "effectiveDate": plan["date"]})
            bump_workspace_revision(workspace, actor_id=ACTOR)
        result = {"changed": len(rows), "taskIds": [row["taskId"] for row in rows], "mapId": str(document.pk),
            "nodeIds": [row["id"] for row in rows], "date": plan["date"], "planDigest": plan["digest"],
            "workspaceRevision": workspace.revision, "mapRevision": document.revision}
        TaskMindMapOperation.objects.create(operation_id=OPERATION_ID, user_id=ACTOR, actor_id=ACTOR,
            fingerprint=plan["digest"], result={"action": "self_acceptance_position_repaired", **result})
        if task_hash != digest(list(TaskItem.objects.order_by("pk").values())):
            raise RuntimeError("A task field changed; rolling back")
        if other_maps != digest(list(TaskMindMapDocument.objects.exclude(pk=plan["mapId"]).order_by("pk").values())):
            raise RuntimeError("An unrelated map changed; rolling back")
        added = {row["id"] for row in rows}
        if [row for row in document.document["nodes"] if row["id"] not in added] != before["nodes"]:
            raise RuntimeError("An existing position changed; rolling back")
        return {**result, "allTaskFieldsUnchanged": True, "otherMapsUnchanged": True, "existingPositionsUnchanged": True}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected-digest", default="")
    args = parser.parse_args()
    print(json.dumps(run(expected_digest=args.expected_digest), ensure_ascii=False, default=str))
