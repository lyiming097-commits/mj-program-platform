"""Repair local personal self-assignments reset to pending by older code.

Read-only by default. Apply only an exact reviewed digest after a database
backup. Keep task content, business dates, workflows and all map positions.
This standalone repair is compatible with the currently deployed backend.
"""
import argparse
import hashlib
import json

from django.db import connection, transaction
from django.utils import timezone

from task_management_api.models import TaskHistoryLog, TaskItem, TaskMindMapOperation, TaskWorkspace
from task_management_api.task_permissions import bump_workspace_revision


ACTOR = "self-acceptance-repair-20261130"
OPERATION_ID = "77188c75-6770-478e-a72b-1a430b24b579"
ACCEPTANCE_FIELDS = ("acceptance_state", "accepted_at", "accepted_by_user_id", "accepted_by_name")


def snapshot(task):
    return {field.attname: getattr(task, field.attname) for field in task._meta.concrete_fields}


def build_plan(workspace, *, lock=False):
    completed = TaskMindMapOperation.objects.filter(operation_id=OPERATION_ID,
        user_id=ACTOR, actor_id=ACTOR).exists()
    tasks = TaskItem.objects.filter(is_task=True, is_deleted=False, record_origin="local",
        assignee_department_id=None, acceptance_state="pending_acceptance").exclude(
        workflow_stage__in=["completed", "terminated"]).exclude(origin_scope="department").order_by("pk")
    if lock:
        tasks = tasks.select_for_update()
    changes, conflicts = [], []
    for task in ([] if completed else tasks.prefetch_related("assignees")):
        people = sorted({row.user_id for row in task.assignees.all() if row.user_id})
        owner = people[0] if len(people) == 1 else task.assignee_user_id
        if not task.created_by_user_id or task.created_by_user_id not in {owner, task.assignee_user_id, *people}:
            continue
        if (len(people) > 1 or (people and task.assignee_user_id and people != [task.assignee_user_id])):
            conflicts.append({"taskId": task.pk, "reason": "负责人数据不一致"})
            continue
        if owner != task.created_by_user_id:
            continue
        if (task.workflow_stage != "processing" or task.pending_action or task.pending_abandon_record_id
                or task.pending_deadline_extension_id or task.pending_leader_intervention_id):
            conflicts.append({"taskId": task.pk, "reason": "已有申请流程，不能自动修正"})
            continue
        changes.append({"task": snapshot(task), "assignees": people})
    plan = {"completed": completed, "workspaceRevision": workspace.revision,
        "changes": changes, "conflicts": conflicts}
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
            raise RuntimeError("Conflicting assignments or approval flows; review the plan first")
        repaired_at = timezone.now()
        for change in plan["changes"]:
            before = change["task"]
            values = {"acceptance_state": "accepted", "accepted_at": repaired_at,
                "accepted_by_user_id": before["created_by_user_id"],
                "accepted_by_name": before["assignee_user_name"] or before["created_by_name"],
                "version": before["version"] + 1, "actor_user_id": ACTOR, "updated_at": repaired_at}
            changed = TaskItem.objects.filter(pk=before["id"], version=before["version"]).update(**values)
            if changed != 1:
                raise RuntimeError("Task changed during acceptance repair")
            task = TaskItem.objects.get(pk=before["id"])
            after = snapshot(task)
            if any(value != after[key] for key, value in before.items() if key not in values):
                raise RuntimeError("Repair changed an unrelated task field")
            TaskHistoryLog.objects.create(target_type="task", target_id=str(task.pk),
                action="self_acceptance_repaired", action_label="自动接收状态修正", actor_user_id=ACTOR,
                actor_name="用户授权的数据修正", summary="本人发起且本人负责，按规则自动接收；非手动接收",
                details={"before": json.loads(json.dumps({key: before[key] for key in ACCEPTANCE_FIELDS}, default=str)),
                    "after": json.loads(json.dumps({key: after[key] for key in ACCEPTANCE_FIELDS}, default=str)),
                    "planDigest": plan["digest"]})
        TaskMindMapOperation.objects.create(operation_id=OPERATION_ID, user_id=ACTOR, actor_id=ACTOR,
            fingerprint=plan["digest"], result={"action": "self_acceptance_repaired",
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
