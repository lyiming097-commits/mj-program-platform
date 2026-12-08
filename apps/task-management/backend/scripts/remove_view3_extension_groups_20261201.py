"""Remove only the two user-confirmed extension fixture labels in view 197.

Read-only by default. Back up the returned plan before applying its digest.
Children are promoted using the normal document operation; no task is deleted.
"""
import argparse
import hashlib
import json

from django.db import connection, transaction

from task_management_api import task_document as graph
from task_management_api.models import TaskHistoryLog, TaskItem, TaskMindMapDocument, TaskMindMapOperation, TaskWorkspace
from task_management_api.task_document_service import _write
from task_management_api.task_permissions import bump_workspace_revision

DOCUMENT_ID = "55c9741d-80d7-571c-9993-a37ec3e13c74"
OWNER = "01333608525827896521"
ACTOR = "view3-extension-groups-20261201"
OPERATION_ID = "384d3ee2-2b7e-41d4-a354-c6ad75f4bc1a"
TARGETS = {f"fixture-case-{role}-processing-extension": f"fixture-stage-{role}-processing"
    for role in ("sender", "receiver")}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def run(expected_digest=""):
    with transaction.atomic():
        applying = bool(expected_digest)
        if not applying and connection.vendor == "postgresql":
            with connection.cursor() as cursor:
                cursor.execute("SET TRANSACTION READ ONLY")
        workspace = (TaskWorkspace.objects.select_for_update() if applying else TaskWorkspace.objects).get(key="default")
        query = TaskMindMapDocument.objects.select_for_update() if applying else TaskMindMapDocument.objects
        document = query.get(pk=DOCUMENT_ID, owner_user_id=OWNER, view_id=197, deleted_at=None)
        receipt = TaskMindMapOperation.objects.filter(operation_id=OPERATION_ID, user_id=OWNER, actor_id=ACTOR).first()
        if receipt:
            return {"changed": 0, "alreadyCompleted": True, "result": receipt.result}
        graph.validate(document.document)
        rows = graph.index(document.document)
        for node_id, parent_id in TARGETS.items():
            row = rows.get(node_id)
            if not row or row.get("type") != "text" or row.get("text") != "延期申请待处理" or row["parentId"] != parent_id:
                raise RuntimeError("Fixture group changed; review before removing anything")
        after = graph.remove(document.document, list(TARGETS), subtree=False)
        if graph.task_ids(after) != graph.task_ids(document.document):
            raise RuntimeError("Task references must remain unchanged")
        promoted = [row["id"] for row in document.document["nodes"] if row["parentId"] in TARGETS]
        plan = {"document": {field.attname: getattr(document, field.attname) for field in document._meta.concrete_fields},
            "removedNodeIds": list(TARGETS), "promotedNodeIds": promoted, "after": after}
        plan["digest"] = digest(plan)
        if not applying:
            return plan
        if expected_digest != plan["digest"]:
            raise RuntimeError("Document changed after review; nothing applied")
        task_hash = digest(list(TaskItem.objects.order_by("pk").values()))
        other_maps = digest(list(TaskMindMapDocument.objects.exclude(pk=document.pk).order_by("pk").values()))
        _write(document, after, ACTOR)
        bump_workspace_revision(workspace, actor_id=ACTOR)
        result = {"changed": len(TARGETS), "documentId": str(document.pk), "revision": document.revision,
            "removedNodeIds": list(TARGETS), "promotedNodeIds": promoted, "planDigest": plan["digest"]}
        for node_id in TARGETS:
            TaskHistoryLog.objects.create(target_type="category", target_id=node_id, target_name="延期申请待处理",
                node_id=f"map:{document.pk}:{node_id}",
                action="extension_fixture_groups_removed", action_label="移除延期测试分组",
                actor_user_id=ACTOR, actor_name="用户授权的测试分组整理",
                summary="仅移除延期申请待处理文本分组；子节点提升一级，任务和引用保留", details=result)
        TaskMindMapOperation.objects.create(operation_id=OPERATION_ID, user_id=OWNER, actor_id=ACTOR,
            fingerprint=plan["digest"], result=result)
        if task_hash != digest(list(TaskItem.objects.order_by("pk").values())):
            raise RuntimeError("Task fields changed; rolling back")
        if other_maps != digest(list(TaskMindMapDocument.objects.exclude(pk=document.pk).order_by("pk").values())):
            raise RuntimeError("Another document changed; rolling back")
        return {**result, "allTasksUnchanged": True, "otherDocumentsUnchanged": True}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected-digest", default="")
    print(json.dumps(run(parser.parse_args().expected_digest), ensure_ascii=False, default=str))
