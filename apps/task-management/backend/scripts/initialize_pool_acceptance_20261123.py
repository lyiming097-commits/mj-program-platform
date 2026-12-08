"""One-time transition of the old unarranged inbox to pending acceptance.

Run a read-only plan first, back it up with the database on the backup disk,
then apply its exact digest together with the new backend release. Never run
this from startup or a read endpoint. Existing receiving-tree positions win.
"""
import argparse
import hashlib
import json
from collections import defaultdict

from django.db import connection, transaction
from django.utils import timezone

from task_management_api.models import TaskHistoryLog, TaskItem, TaskMindMapDocument, TaskMindMapOperation, TaskWorkspace
from task_management_api.task_permissions import bump_workspace_revision
from task_management_api.task_acceptance import is_self_assignment


ACTOR = "pool-acceptance-init-20261123"
OPERATION_ID = "606ce73b-1c91-440a-b6bf-2712f2beb8a1"
PERSONAL_KINDS = {"daily", "collection", "memo"}


def snapshot(task):
    return {field.attname: getattr(task, field.attname) for field in task._meta.concrete_fields}


def build_plan(workspace, *, lock=False):
    completed = TaskMindMapOperation.objects.filter(operation_id=OPERATION_ID,
        user_id=ACTOR, actor_id=ACTOR).exists()
    if not workspace.document_storage_version:
        raise RuntimeError("Task documents must be migrated before initializing acceptance")
    documents = TaskMindMapDocument.objects.filter(deleted_at=None).order_by("pk")
    if lock:
        documents = documents.select_for_update()
    documents = list(documents)
    positions = defaultdict(set)
    for document in documents:
        if document.scope == "person" and document.kind in PERSONAL_KINDS:
            scope = ("person", document.owner_user_id)
        elif document.scope == "department" and document.kind == "tree":
            scope = ("department", document.department_id)
        else:
            continue
        positions[scope].update(str(row["taskId"]) for row in document.document.get("nodes", [])
            if row.get("type") in {"task", "reference"} and row.get("taskId"))
    tasks = TaskItem.objects.filter(is_task=True, is_deleted=False, record_origin="local",
        acceptance_state="accepted").exclude(workflow_stage__in=["completed", "terminated"]).order_by("pk")
    if lock:
        tasks = tasks.select_for_update()
    changes, conflicts = [], []
    for task in ([] if completed else tasks.prefetch_related("assignees")):
        assignees = sorted({row.user_id for row in task.assignees.all() if row.user_id})
        owner = task.assignee_user_id or (assignees[0] if len(assignees) == 1 else "")
        if task.assignee_department_id:
            # Match the old department inbox, not every unplaced department task.
            if (task.source_scope or task.origin_scope) not in {"company", "department"}:
                continue
            scope = ("department", task.assignee_department_id)
        elif owner:
            scope = ("person", owner)
        else:
            continue
        if str(task.pk) in positions[scope]:
            continue
        if task.workflow_stage != "processing" or task.pending_action or task.pending_abandon_record_id:
            conflicts.append({"taskId": task.pk, "reason": "已有待确认流程，不能自动重置"})
            continue
        if len(assignees) > 1 or (task.assignee_department_id and (owner or assignees)) or (
                task.assignee_user_id and assignees and assignees != [task.assignee_user_id]):
            conflicts.append({"taskId": task.pk, "reason": "负责人数据不一致"})
            continue
        if is_self_assignment(task, user_id=owner, department_id=task.assignee_department_id):
            continue
        changes.append({"task": snapshot(task), "scope": scope, "assignees": assignees})
    plan = {"completed": completed, "workspaceRevision": workspace.revision,
        "documents": [{"id": str(doc.pk), "revision": doc.revision,
            "hash": hashlib.sha256(json.dumps(doc.document, sort_keys=True).encode()).hexdigest()}
            for doc in documents], "changes": changes, "conflicts": conflicts}
    plan["digest"] = hashlib.sha256(json.dumps(plan, sort_keys=True, default=str).encode()).hexdigest()
    return plan


def run(*, expected_digest=""):
    applying = bool(expected_digest)
    with transaction.atomic():
        if not applying and connection.vendor == "postgresql":
            with connection.cursor() as cursor:
                cursor.execute("SET TRANSACTION READ ONLY")
        workspace = (TaskWorkspace.objects.select_for_update() if applying else TaskWorkspace.objects).get()
        plan = build_plan(workspace, lock=applying)
        if not applying:
            return plan
        if plan["digest"] != expected_digest:
            raise RuntimeError("Data changed since the reviewed plan; no changes applied")
        if plan["completed"]:
            return {"changed": 0, "alreadyCompleted": True}
        if plan["conflicts"]:
            raise RuntimeError("Inbox contains conflicting assignments or approval flows; review the plan first")
        for change in plan["changes"]:
            before = change["task"]
            values = {"acceptance_state": "pending_acceptance", "accepted_at": None,
                "accepted_by_user_id": "", "accepted_by_name": "", "version": before["version"] + 1,
                "actor_user_id": ACTOR, "updated_at": timezone.now()}
            changed = TaskItem.objects.filter(pk=before["id"], version=before["version"]).update(**values)
            if changed != 1:
                raise RuntimeError("Task changed while initializing acceptance")
            task = TaskItem.objects.get(pk=before["id"])
            after = snapshot(task)
            if any(value != after[key] for key, value in before.items() if key not in values):
                raise RuntimeError("Initialization changed an unrelated task field")
            TaskHistoryLog.objects.create(target_type="task", target_id=str(task.pk),
                action="pool_acceptance_reset", action_label="任务池改为待接收", actor_user_id=ACTOR,
                actor_name="用户授权的数据整理", summary="未入接收方树的历史任务改为待接收",
                details={"before": json.loads(json.dumps({key: before[key] for key in values
                    if key not in {"version", "actor_user_id", "updated_at"}}, default=str)),
                    "planDigest": plan["digest"]})
        TaskMindMapOperation.objects.create(operation_id=OPERATION_ID, user_id=ACTOR, actor_id=ACTOR,
            fingerprint=plan["digest"], result={"action": "pool_acceptance_initialized",
                "taskIds": [row["task"]["id"] for row in plan["changes"]], "planDigest": plan["digest"]})
        if plan["changes"]:
            bump_workspace_revision(workspace, actor_id=ACTOR)
        return {"changed": len(plan["changes"]), "planDigest": plan["digest"],
            "workspaceRevision": workspace.revision}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected-digest", default="")
    args = parser.parse_args()
    print(json.dumps(run(expected_digest=args.expected_digest), ensure_ascii=False, default=str))
