"""Remove the two historical cycle labels once, without reserving future text."""
import hashlib
import json

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone

from task_management_api.models import AppConfigurationRevision, TaskHistoryLog, TaskItem, TaskWorkspace
from task_management_api.task_permissions import bump_workspace_revision


CLEANUP_KEY = "task-cycle-label-cleanup-20261113"
OLD_LABELS = {"短期", "长期"}


def build_plan(lock=False):
    query = TaskItem.objects.filter(is_task=True).exclude(task_labels=[]).order_by("pk")
    if lock:
        query = query.select_for_update()
    tasks, changes = [], []
    for task in query.only("id", "task_labels", "version", "is_deleted"):
        before = task.task_labels
        after = [label for label in before if label not in OLD_LABELS]
        if before == after:
            continue
        tasks.append(task)
        changes.append({"id": task.pk, "version": task.version, "before": before, "after": after})
    digest = hashlib.sha256(json.dumps(changes, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    return tasks, changes, {"taskCount": len(tasks), "deletedTaskCount": sum(task.is_deleted for task in tasks),
        "removedLabelCount": sum(len(row["before"]) - len(row["after"]) for row in changes), "planDigest": digest}


class Command(BaseCommand):
    help = "Preview/apply one-time removal of historical 短期/长期 labels; future additions remain valid."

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
                raise CommandError("No workspace exists")
            if AppConfigurationRevision.objects.filter(key=CLEANUP_KEY).exists():
                self.stdout.write(json.dumps({"alreadyApplied": True, "taskCount": 0}))
                return
            tasks, changes, report = build_plan(lock=apply)
            report.update(apply=apply, alreadyApplied=False)
            if apply:
                if options["expected_plan"] != report["planDigest"]:
                    raise CommandError("Cleanup plan changed; obtain a fresh read-only preview")
                changed_at = timezone.now()
                for task, change in zip(tasks, changes):
                    # Avoid TaskItem.save's unrelated date normalization.
                    TaskItem.objects.filter(pk=task.pk).update(task_labels=change["after"],
                        version=task.version + 1, actor_user_id=CLEANUP_KEY, updated_at=changed_at)
                    TaskHistoryLog.objects.create(target_type="task", target_id=str(task.pk),
                        action="cycle_labels_cleaned", action_label="清理历史周期标签",
                        actor_user_id=CLEANUP_KEY, actor_name="用户授权的数据清理",
                        summary="一次性移除历史短期／长期文本标签，任务周期及其他标签保持",
                        details={**change, "versionAfter": task.version + 1, "planDigest": report["planDigest"]})
                AppConfigurationRevision.objects.create(key=CLEANUP_KEY, revision=1)
                if tasks:
                    report["revision"] = bump_workspace_revision(workspace, actor_id=CLEANUP_KEY)
            self.stdout.write(json.dumps(report, ensure_ascii=False))
