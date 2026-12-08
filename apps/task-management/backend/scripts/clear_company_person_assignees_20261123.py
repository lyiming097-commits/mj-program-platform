"""User-authorized one-time cleanup; execute with Django shell, never at startup.

Print a read-only plan first. Apply only with --expected-digest from that plan
after taking a database backup. Scope is local task originals in the company
document, including originals moved there from a historical personal source.
"""
import argparse
import hashlib
import json

from django.db import connection, transaction
from django.utils import timezone

from task_management_api.models import TaskAssignee, TaskHistoryLog, TaskItem, TaskMindMapDocument, TaskWorkspace
from task_management_api.task_acceptance import acceptance_state, synchronize_assignment
from task_management_api.task_permissions import bump_workspace_revision

ACTOR = "company-owner-clear-20261123"


def snapshot(task):
    return {field.attname: getattr(task, field.attname) for field in task._meta.concrete_fields}


def build_plan(*, lock=False):
    documents = TaskMindMapDocument.objects.filter(scope="company", deleted_at=None).order_by("pk")
    if lock:
        documents = documents.select_for_update()
    documents = list(documents)
    originals = {(str(doc.pk), str(node["id"])): str(node["taskId"])
        for doc in documents for node in doc.document["nodes"] if node["type"] == "task"}
    tasks = TaskItem.objects.filter(original_document_id__in=[doc.pk for doc in documents],
        is_task=True, is_deleted=False, record_origin="local").order_by("pk")
    if lock:
        tasks = tasks.select_for_update()
    changes = []
    for task in tasks.prefetch_related("assignees"):
        assignees = list(task.assignees.values())
        if not task.assignee_user_id and not assignees:
            continue
        if originals.get((str(task.original_document_id), task.original_document_node_id)) != str(task.pk):
            raise RuntimeError("Original pointer does not match company document")
        if task.assignee_department_id:
            raise RuntimeError("Conflicting department and person assignments require review")
        changes.append({"task": snapshot(task), "assignees": assignees})
    plan = {"documents": [{"id": str(doc.pk), "revision": doc.revision,
        "hash": hashlib.sha256(json.dumps(doc.document, sort_keys=True).encode()).hexdigest()} for doc in documents],
        "changes": changes}
    plan["digest"] = hashlib.sha256(json.dumps(plan, sort_keys=True, default=str).encode()).hexdigest()
    return plan


def run(*, expected_digest=""):
    apply = bool(expected_digest)
    with transaction.atomic():
        if not apply and connection.vendor == "postgresql":
            with connection.cursor() as cursor:
                cursor.execute("SET TRANSACTION READ ONLY")
        workspace = (TaskWorkspace.objects.select_for_update() if apply else TaskWorkspace.objects).get()
        plan = build_plan(lock=apply)
        if not apply:
            return plan
        if plan["digest"] != expected_digest:
            raise RuntimeError("Data changed since the reviewed backup plan; no changes applied")
        for change in plan["changes"]:
            before = change["task"]
            task = TaskItem.objects.get(pk=before["id"])
            fields = {"assignee_user_id", "assignee_user_name"}
            task.assignee_user_id = task.assignee_user_name = ""
            synchronize_assignment(task, fields, workflow_stage=task.workflow_stage)
            # Also clear legacy row-only assignments; the public state derives
            # 'unassigned' from the absence of both assignment representations.
            fields.update(("acceptance_state", "accepted_at", "accepted_by_user_id", "accepted_by_name"))
            task.acceptance_state = "pending_acceptance"
            task.accepted_at = None
            task.accepted_by_user_id = task.accepted_by_name = ""
            values = {TaskItem._meta.get_field(name).attname: getattr(task, TaskItem._meta.get_field(name).attname)
                for name in fields}
            values.update(version=task.version + 1, actor_user_id=ACTOR, updated_at=timezone.now())
            TaskAssignee.objects.filter(task=task).delete()
            TaskItem.objects.filter(pk=task.pk, version=task.version).update(**values)
            task.refresh_from_db()
            assert acceptance_state(task) == "unassigned"
            assert all(snapshot(task)[key] == value for key, value in before.items() if key not in values)
            TaskHistoryLog.objects.create(target_type="task", target_id=str(task.pk),
                action="company_person_assignment_cleared", action_label="公司任务负责人清空",
                actor_user_id=ACTOR, actor_name="用户授权的数据整理",
                summary=f"负责人：{before['assignee_user_name'] or '个人'} → 未分配",
                details={"before": json.loads(json.dumps({name: before[name] for name in values
                    if name not in {"version", "actor_user_id", "updated_at"}}, default=str)),
                    "planDigest": plan["digest"]})
        if plan["changes"]:
            bump_workspace_revision(workspace, actor_id=ACTOR)
        assert not build_plan()["changes"]
        return {"changed": len(plan["changes"]), "taskIds": [row["task"]["id"] for row in plan["changes"]],
            "planDigest": plan["digest"], "workspaceRevision": workspace.revision}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected-digest", default="")
    args = parser.parse_args()
    print(json.dumps(run(expected_digest=args.expected_digest), ensure_ascii=False, default=str))
