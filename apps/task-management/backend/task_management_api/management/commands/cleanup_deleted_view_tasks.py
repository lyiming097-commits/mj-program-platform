"""Explicit maintenance of tasks created in deleted custom views.

This is not scheduled and does not change the delete-view endpoint. The default
is a read-only preview; applying requires the exact reviewed plan digest.
"""
import hashlib
import json

from django.core.management.base import BaseCommand, CommandError
from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection, transaction

from task_management_api import task_views as api
from task_management_api.models import (
    TaskHistoryLog, TaskItem, TaskPoolState, TaskTodoTimelineVersion,
    TaskTreeNode, TaskUserView, TaskWorkspace,
)
from task_management_api.task_identity import delete_todo_positions


ACTOR = "deleted-view-cleanup-20261111"


def json_value(value):
    return json.loads(json.dumps(value, cls=DjangoJSONEncoder, ensure_ascii=False))


def touches(version, task_ids):
    return bool(task_ids.intersection(map(str, version.task_placements))) or any(
        str(row.get("contentTaskId")) in task_ids or str(row.get("parentTaskId")) in task_ids
        for row in [*version.categories, *version.task_placements.values()]
    )


class Command(BaseCommand):
    help = "Preview or explicitly clean up surviving tasks whose creation view was deleted."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--expected-plan", default="")

    def handle(self, *args, **options):
        apply = options["apply"]
        with transaction.atomic():
            if not apply and connection.vendor == "postgresql":
                with connection.cursor() as cursor:
                    cursor.execute("SET TRANSACTION READ ONLY")
            workspace = (TaskWorkspace.objects.select_for_update() if apply else TaskWorkspace.objects).first()
            if workspace is None:
                raise CommandError("No task workspace exists.")
            views = TaskUserView.objects.filter(is_deleted=True, key="").order_by("pk")
            if apply:
                views = views.select_for_update()
            view_ids = list(views.values_list("pk", flat=True))
            candidates = TaskItem.objects.filter(is_task=True, is_deleted=False, source_view_id__in=view_ids).order_by("pk")
            if apply:
                candidates = candidates.select_for_update()
            tasks = list(candidates)
            ids = {str(task.pk) for task in tasks}
            if not ids:
                self.stdout.write(json.dumps({"apply": apply, "taskCount": 0, "changed": False}))
                return
            # This maintenance operation is intentionally restricted to the
            # reviewed orphan case; new live/parked placements require a new review.
            if TaskTreeNode.objects.filter(task_id__in=ids, is_deleted=False).exists():
                raise CommandError("A candidate has a live ordinary position; review it before cleanup.")
            if TaskItem.objects.filter(parent_id__in=ids, is_deleted=False).exists():
                raise CommandError("A candidate has live legacy children; review them before cleanup.")
            if any(str(row.get("contentTaskId")) in ids for pool in TaskPoolState.objects.all()
                   for row in pool.categories):
                raise CommandError("A candidate has a parked branch; review it before cleanup.")
            versions = [row for row in TaskTodoTimelineVersion.objects.filter(is_archived=False).order_by("pk")
                        if touches(row, ids)]
            basis = json_value({
                "tasks": list(TaskItem.objects.filter(pk__in=ids).order_by("pk").values()),
                "views": list(TaskUserView.objects.filter(pk__in={task.source_view_id for task in tasks}).order_by("pk").values()),
                "nodes": list(TaskTreeNode.objects.filter(task_id__in=ids).order_by("pk").values()),
                "datedVersions": list(TaskTodoTimelineVersion.objects.filter(pk__in=[v.pk for v in versions]).order_by("pk").values()),
            })
            fingerprint = hashlib.sha256(json.dumps(basis, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
            report = {"apply": apply, "planDigest": fingerprint, "taskCount": len(tasks),
                      "tasks": [{"id": task.pk, "title": task.content, "sourceViewId": task.source_view_id,
                                 "creator": task.created_by_name, "version": task.version} for task in tasks],
                      "affectedDateVersions": [row.pk for row in versions]}
            if apply:
                if options["expected_plan"] != fingerprint:
                    raise CommandError("Missing or changed preview digest. Review a fresh preview first.")
                changes = []
                for task in tasks:
                    before = next(row for row in basis["tasks"] if row["id"] == task.pk)
                    removed_ids, promoted_ids, removed_nodes = api._soft_delete_task_tree_nodes(task, actor_id=ACTOR)
                    dated = delete_todo_positions(task.pk)
                    task.is_deleted = True
                    task.version += 1
                    task.actor_user_id = ACTOR
                    task.save(update_fields=["is_deleted", "version", "actor_user_id", "updated_at"])
                    history = TaskHistoryLog.objects.create(
                        target_type="task", target_id=str(task.pk), target_name=task.content[:255],
                        action="deleted_view_task_cleaned", action_label="清理已删除视图遗留任务",
                        actor_user_id=ACTOR, actor_name="用户授权的数据清理",
                        summary="按用户要求删除原始创建视图已删除的遗留任务及引用；其他来源任务不变",
                        details=json_value({"before": before, "versionAfter": task.version,
                            "sourceViewId": task.source_view_id, "planDigest": fingerprint,
                            "removedNodeIds": removed_ids, "promotedNodeIds": promoted_ids,
                            "removedNodes": removed_nodes, "datedChanges": dated}),
                    )
                    changes.append({"taskId": task.pk, "historyId": history.pk, "versionAfter": task.version,
                                    "dateVersions": [row["id"] for row in dated]})
                report.update(changed=True, changes=changes,
                              revision=api.bump_workspace_revision(workspace, actor_id=ACTOR))
                if TaskItem.objects.filter(pk__in=ids, is_deleted=False).exists():
                    raise CommandError("Cleanup verification failed; rolled back.")
            self.stdout.write(json.dumps(report, ensure_ascii=False, cls=DjangoJSONEncoder))


if __name__ == "__main__":
    import sys
    Command().run_from_argv(["manage.py", "cleanup_deleted_view_tasks", *sys.argv[1:]])
