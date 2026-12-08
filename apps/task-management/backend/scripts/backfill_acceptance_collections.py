"""Backfill permanent personal receipt positions; never create daily entries.

Default is read-only. Apply a reviewed digest after backup, with the matching
backend release. Existing positions, task fields and original pointers stay put.
"""
import argparse
from copy import deepcopy
import hashlib
import json
import uuid

from django.db import connection, transaction

from task_management_api import task_document as graph
from task_management_api.models import TaskHistoryLog, TaskItem, TaskMindMapDocument, TaskMindMapOperation, TaskWorkspace
from task_management_api.task_document_service import document_key
from task_management_api.task_permissions import bump_workspace_revision
from task_management_api.task_views import _task_assignee_items


ACTOR = "acceptance-collection-backfill"


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def build_plan(workspace, *, lock=False):
    query = TaskItem.objects.filter(is_task=True, is_deleted=False, record_origin="local",
        acceptance_state="accepted", assignee_department_id=None).order_by("pk")
    if lock:
        query = query.select_for_update()
    tasks = list(query.prefetch_related("assignees"))
    owners = {str(row["userId"]) for task in tasks for row in _task_assignee_items(task) if row["userId"]}
    keys = [document_key("person", None, owner, kind="collection") for owner in sorted(owners)]
    maps = TaskMindMapDocument.objects.filter(key__in=keys).order_by("pk")
    if lock:
        maps = maps.select_for_update()
    collections = {row.key: row for row in maps}
    originals = {str(row.pk): row for row in TaskMindMapDocument.objects.filter(
        pk__in={task.original_document_id for task in tasks if task.original_document_id})}
    positions = {key: set(graph.task_ids(doc.document)) for key, doc in collections.items()}
    missing, skipped = [], []
    for task in tasks:
        recipients = sorted({str(row["userId"]) for row in _task_assignee_items(task) if row["userId"]})
        if not recipients:
            continue
        original = originals.get(str(task.original_document_id))
        node = next((row for row in original.document.get("nodes", [])
            if row.get("id") == task.original_document_node_id and row.get("type") == "task"
            and row.get("taskId") == str(task.pk)), None) if original and not original.deleted_at else None
        if not node:
            skipped.append({"taskId": str(task.pk), "reason": "original_unavailable"})
            continue
        for owner in recipients:
            key = document_key("person", None, owner, kind="collection")
            document = collections.get(key)
            if document and document.deleted_at:
                skipped.append({"taskId": str(task.pk), "ownerUserId": owner, "reason": "collection_deleted"})
                continue
            if str(task.pk) not in positions.get(key, set()):
                missing.append({"taskId": str(task.pk), "ownerUserId": owner, "key": key,
                    "taskVersion": task.version, "originalMapId": str(original.pk), "originalNodeId": node["id"],
                    "originalRevision": original.revision})
    affected = sorted({item["key"] for item in missing})
    plan = {"workspaceRevision": workspace.revision, "missing": missing, "skipped": skipped,
        "collections": {key: {"id": str(collections[key].pk), "revision": collections[key].revision,
            "documentDigest": digest(collections[key].document)} if key in collections else None for key in affected}}
    plan["digest"] = digest(plan)
    return plan


def run(*, expected_digest=""):
    with transaction.atomic():
        applying = bool(expected_digest)
        if not applying and connection.vendor == "postgresql":
            with connection.cursor() as cursor:
                cursor.execute("SET TRANSACTION READ ONLY")
        workspace = (TaskWorkspace.objects.select_for_update() if applying else TaskWorkspace.objects).get(key="default")
        if workspace.document_storage_version < 1:
            raise RuntimeError("Document storage is required")
        plan = build_plan(workspace, lock=applying)
        if not applying:
            return plan
        if expected_digest != plan["digest"]:
            raise RuntimeError("Data changed since the reviewed plan; no changes applied")
        if not plan["missing"]:
            return {"changed": 0, "skipped": plan["skipped"]}
        from task_management_api.task_acceptance_positions import personal_collection_position
        task_fields = digest(list(TaskItem.objects.order_by("pk").values()))
        keys = list(plan["collections"])
        other_maps = digest(list(TaskMindMapDocument.objects.exclude(key__in=keys).order_by("pk").values()))
        before = {row.key: deepcopy(row.document) for row in TaskMindMapDocument.objects.filter(key__in=keys)}
        changes = []
        for item in plan["missing"]:
            task = TaskItem.objects.get(pk=item["taskId"])
            position = personal_collection_position(task, item["ownerUserId"], ACTOR)
            if not position["changed"]:
                raise RuntimeError("Reviewed missing position already exists; rolling back")
            change = {**item, "mapId": position["mapId"], "nodeId": position["nodeIds"][0]}
            changes.append(change)
            TaskHistoryLog.objects.create(target_type="task", target_id=item["taskId"],
                action="acceptance_collection_backfilled", action_label="补齐全部任务位置",
                actor_user_id=ACTOR, actor_name="用户授权的数据修正",
                summary="在接收人的全部任务根末尾补入引用，保留本体、日期安排和业务内容",
                details={"planDigest": plan["digest"], **change})
        bump_workspace_revision(workspace, actor_id=ACTOR)
        for doc in TaskMindMapDocument.objects.filter(key__in=keys):
            added = {item["nodeId"] for item in changes if item["mapId"] == str(doc.pk)}
            remaining = [row for row in doc.document["nodes"] if row["id"] not in added]
            expected = before[doc.key]["nodes"] if doc.key in before else graph.new_document("全部任务")["nodes"]
            if remaining != expected:
                raise RuntimeError("An existing position changed; rolling back")
        if task_fields != digest(list(TaskItem.objects.order_by("pk").values())):
            raise RuntimeError("A task field changed; rolling back")
        if other_maps != digest(list(TaskMindMapDocument.objects.exclude(key__in=keys).order_by("pk").values())):
            raise RuntimeError("An unrelated map changed; rolling back")
        result = {"changed": len(changes), "positions": changes, "skipped": plan["skipped"],
            "workspaceRevision": workspace.revision, "planDigest": plan["digest"],
            "allTaskFieldsUnchanged": True, "otherMapsUnchanged": True, "existingPositionsUnchanged": True}
        TaskMindMapOperation.objects.create(operation_id=uuid.uuid5(uuid.NAMESPACE_URL, ACTOR + plan["digest"]),
            user_id=ACTOR, actor_id=ACTOR, fingerprint=plan["digest"], result=result)
        return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected-digest", default="")
    args = parser.parse_args()
    print(json.dumps(run(expected_digest=args.expected_digest), ensure_ascii=False, default=str))
