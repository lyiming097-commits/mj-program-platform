"""One-off, explicitly reviewed department cleanup; ordinary settings only disable."""
import hashlib
import json

from django.core.management.base import BaseCommand, CommandError
from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection, transaction
from django.db.models import F, Q
from django.utils import timezone

from task_management_api import task_views as api
from task_management_api.models import (
    TaskDepartment, TaskDepartmentDirectoryState, TaskDepartmentMember, TaskDepartmentUsageAudit, TaskDepartmentUsageScope,
    TaskHistoryLog, TaskItem, TaskPoolState, TaskTreeNode, TaskWorkspace,
)
from task_management_api.task_identity import delete_todo_positions_many, prune_content_positions

ACTOR = "department-cleanup-20261118"


def serial(value):
    return json.loads(json.dumps(value, ensure_ascii=False, cls=DjangoJSONEncoder))


class Command(BaseCommand):
    help = "Preview a one-time cleanup using exact ID:NAME targets; never scheduled."

    def add_arguments(self, parser):
        parser.add_argument("--department", action="append", required=True, help="Exact custom ID:NAME")
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--expected-plan", default="")

    def handle(self, *args, **options):
        targets = {}
        for value in options["department"]:
            key, sep, name = value.partition(":")
            if not sep or not key.isdigit() or not name or key in targets:
                raise CommandError("Use unique exact ID:NAME targets.")
            targets[key] = name
        apply = options["apply"]
        with transaction.atomic():
            if not apply and connection.vendor == "postgresql":
                with connection.cursor() as cursor:
                    cursor.execute("SET TRANSACTION READ ONLY")
            workspace = (TaskWorkspace.objects.select_for_update() if apply else TaskWorkspace.objects).get(key="default")
            state = (TaskDepartmentUsageScope.objects.select_for_update() if apply else TaskDepartmentUsageScope.objects).get(key="custom-departments")
            by_id = {g["id"]: g for g in state.rules}
            if any(key not in by_id or by_id[key]["name"] != name for key, name in targets.items()):
                raise CommandError("Target config ID/name changed or already removed; review the targets.")
            groups = [g for g in state.rules if g["id"] not in targets]
            ids = {int(key) for key in targets}
            ids.update(int(old) for key in targets for old in by_id[key].get("legacyIds", []))
            kept = {int(g["id"]) for g in groups} | {int(old) for g in groups for old in g.get("legacyIds", [])}
            if ids & kept:
                raise CommandError("A legacy department also belongs to a surviving group.")
            rows = list(TaskDepartment.objects.filter(pk__in=ids).order_by("pk").values())
            if {row["id"] for row in rows} != ids or any(
                    row["directory_source"] != "custom" or row["name"] != targets[str(row["id"])]
                    for row in rows if str(row["id"]) in targets):
                raise CommandError("Physical department ID/name/type changed.")
            # Creation provenance is authoritative; references and current layout
            # inside a removed department do not make an unrelated task deletable.
            source = Q(source_scope="department", source_department_id__in=ids) | Q(
                source_scope="", origin_scope="department", origin_department_id__in=ids)
            tasks = TaskItem.objects.filter(is_deleted=False).filter(source | Q(assignee_department_id__in=ids)).order_by("pk")
            if apply:
                tasks = tasks.select_for_update()
            tasks = list(tasks)
            deleted = [t for t in tasks if (t.source_scope == "department" and t.source_department_id in ids)
                       or (not t.source_scope and t.origin_scope == "department" and t.origin_department_id in ids)]
            delete_ids = {t.pk for t in deleted}
            assigned = [t for t in tasks if t.pk not in delete_ids and t.assignee_department_id in ids]
            before_tasks = {row["id"]: row for row in TaskItem.objects.order_by("pk").values()}
            basis = serial({"revision": workspace.revision, "configRevision": state.revision, "rules": state.rules,
                            "departments": rows, "tasks": [before_tasks[t.pk] for t in tasks]})
            digest = hashlib.sha256(json.dumps(basis, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
            report = {"apply": apply, "planDigest": digest, "departments": targets, "physicalIds": sorted(ids),
                      "deleteTaskIds": sorted(delete_ids), "clearAssigneeTaskIds": [t.pk for t in assigned],
                      "deleteTaskCount": len(deleted), "clearAssigneeCount": len(assigned)}
            if not apply:
                self.stdout.write(json.dumps(report, ensure_ascii=False))
                return
            if options["expected_plan"] != digest:
                raise CommandError("Preview digest missing or changed; review a fresh preview.")
            node_changes = []
            for task in deleted:
                removed, promoted, snapshots = api._soft_delete_task_tree_nodes(task, actor_id=ACTOR)
                node_changes.append({"taskId": task.pk, "removedNodeIds": removed,
                                     "promotedNodeIds": promoted, "removedNodes": snapshots})
            # Lift surviving legacy children past the deleted contents, too.
            by_task = {t.pk: t for t in deleted}
            lifted_ids = set()
            now = timezone.now()
            for child in TaskItem.objects.select_for_update().filter(parent_id__in=delete_ids, is_deleted=False).exclude(pk__in=delete_ids):
                parent, seen = child.parent_id, set()
                while parent in by_task and parent not in seen:
                    seen.add(parent)
                    parent = by_task[parent].parent_id
                child.parent_id = None if parent in seen else parent
                child.version += 1
                child.actor_user_id = ACTOR
                child.save(update_fields=["parent", "version", "actor_user_id", "updated_at"])
                lifted_ids.add(child.pk)
            dated = delete_todo_positions_many(delete_ids)
            pool_changes = []
            if delete_ids:
                for pool in TaskPoolState.objects.select_for_update().order_by("pk"):
                    pruned = prune_content_positions(pool.categories, {}, delete_ids)
                    if pruned is None:
                        continue
                    pool_changes.append({"id": pool.pk, "before": pool.categories})
                    pool.categories = pruned[0]
                    pool.version += 1
                    pool.save(update_fields=["categories", "version", "updated_at"])
                TaskItem.objects.filter(pk__in=delete_ids).update(is_deleted=True, version=F("version")+1,
                    actor_user_id=ACTOR, updated_at=now)
            assigned_ids = {t.pk for t in assigned}
            TaskItem.objects.filter(pk__in=assigned_ids).update(assignee_department=None, assignee_department_name="",
                version=F("version")+1, actor_user_id=ACTOR, updated_at=now)
            for task in tasks:
                TaskHistoryLog.objects.create(target_type="task", target_id=str(task.pk), target_name=task.content[:255],
                    action="department_cleanup", action_label="清理指定部门", actor_user_id=ACTOR,
                    actor_name="用户授权的数据清理", summary="删除部门发起的任务" if task.pk in delete_ids else "清空已移除部门负责人",
                    details=serial({"before": before_tasks[task.pk], "planDigest": digest,
                                    "deleted": task.pk in delete_ids}))
            TaskDepartment.objects.filter(pk__in=ids).update(is_active=False, is_selectable=False,
                manager_user_id="", manager_name="", updated_by=ACTOR, updated_at=now)
            TaskDepartmentMember.objects.filter(department_id__in=ids).delete()
            TaskDepartmentUsageAudit.objects.create(before_rules=state.rules, after_rules=groups,
                revision=state.revision+1,
                org_revision=TaskDepartmentDirectoryState.objects.filter(pk=1).values_list("org_revision", flat=True).first() or 0,
                user_id=ACTOR, actor_user_id=ACTOR)
            state.rules, state.revision, state.updated_by = groups, state.revision+1, ACTOR
            state.save()
            revision = api.bump_workspace_revision(workspace, actor_id=ACTOR)
            # Full-field verification: unrelated task contents and all task
            # identities survive unchanged. Position repair may touch legacy parents.
            changed_ids = delete_ids | assigned_ids | lifted_ids
            after_tasks = {row["id"]: row for row in TaskItem.objects.order_by("pk").values()}
            if before_tasks.keys() != after_tasks.keys() or any(
                    before != after_tasks[key] for key, before in before_tasks.items() if key not in changed_ids):
                raise CommandError("An unrelated task changed; cleanup rolled back.")
            for key in changed_ids:
                allowed = {"version", "actor_user_id", "updated_at"}
                if key in assigned_ids:
                    allowed |= {"assignee_department_id", "assignee_department_name"}
                if key in delete_ids:
                    allowed.add("is_deleted")
                if key in lifted_ids:
                    allowed.add("parent_id")
                if any(value != after_tasks[key][field] for field, value in before_tasks[key].items() if field not in allowed):
                    raise CommandError("A target task changed outside the cleanup fields; rolled back.")
            if (TaskItem.objects.filter(pk__in=delete_ids, is_deleted=False).exists()
                    or TaskItem.objects.filter(is_deleted=False, assignee_department_id__in=ids).exists()
                    or TaskTreeNode.objects.filter(task_id__in=delete_ids, is_deleted=False).exists()
                    or TaskDepartment.objects.filter(pk__in=ids, is_active=True).exists()):
                raise CommandError("Cleanup verification failed; transaction rolled back.")
            report.update(changed=True, revision=revision, configRevision=state.revision,
                          nodeChanges=node_changes, datedChanges=dated, poolChanges=pool_changes,
                          liftedTaskIds=sorted(lifted_ids), unrelatedTasksUnchanged=True)
            self.stdout.write(json.dumps(serial(report), ensure_ascii=False))


if __name__ == "__main__":
    import sys
    Command().run_from_argv(["manage.py", "retire_custom_departments", *sys.argv[1:]])
