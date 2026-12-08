"""Explicit, reviewed cleanup of tasks whose last real position was removed.

Default execution is read-only. This is never called by normal reads or workers.
Generated intake leaves are not real positions; ambiguous/manual branches are.
"""
import hashlib
import json
from collections import defaultdict

from django.core.management.base import BaseCommand, CommandError
from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection, transaction
from django.db.models import Q

from task_management_api import daily_arrangements, task_views as api, todo_timeline
from task_management_api.models import (
    TaskHistoryLog, TaskItem, TaskPoolState, TaskTodoTimelineVersion,
    TaskTreeNode, TaskUserView, TaskWorkspace,
)
from task_management_api.task_identity import delete_todo_positions_many


ACTOR = "unplaced-task-cleanup-20261112"
AUTO_ROLES = {"incoming", "external-created"}
MANUAL_ACTIONS = ["timeline_move", "timeline_reference", "timeline_copy", "timeline_group", "timeline_group-task"]


def json_value(value):
    return json.loads(json.dumps(value, cls=DjangoJSONEncoder, ensure_ascii=False))


def digest(value):
    return hashlib.sha256(json.dumps(json_value(value), ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def build_plan():
    """Read raw saved data only: no reconciliation, adoption or date rollover."""
    tasks = list(TaskItem.objects.filter(is_task=True, is_deleted=False, record_origin="local").select_related(
        "source_view", "original_node").order_by("pk"))
    by_id = {task.pk: task for task in tasks}
    protected = defaultdict(list)
    auto_positions = defaultdict(list)
    # A surviving ordinary node is deliberately protected even if its UI is
    # currently hidden, its department inactive, or it belongs to an old tree.
    for node in TaskTreeNode.objects.filter(task_id__in=by_id, is_deleted=False).order_by("pk"):
        protected[node.task_id].append({"kind": "ordinary", "nodeId": node.pk})
    for parent in TaskItem.objects.filter(parent_id__in=by_id, is_deleted=False).values_list("parent_id", flat=True):
        protected[parent].append({"kind": "legacy-child"})

    versions = list(TaskTodoTimelineVersion.objects.filter(is_archived=False).order_by("pk"))
    auto_root_ids = defaultdict(set)
    for version in versions:
        if not version.date_only:
            auto_root_ids[version.owner_user_id].update(str(row["id"]) for row in version.categories
                if row.get("defaultRole") in AUTO_ROLES and not row.get("contentTaskId"))
    manual = defaultdict(set)
    history_rows = list(TaskHistoryLog.objects.filter(action__in=[*MANUAL_ACTIONS, "timeline_remove"],
        node_id__startswith="timeline:task:").exclude(summary__contains="每日安排").order_by("created_at", "pk"))
    for event in history_rows:
        owner = str(event.details.get("ownerUserId", "")) if isinstance(event.details, dict) else ""
        value = str(event.node_id).rsplit(":", 1)[-1]
        if not value.isdigit():
            continue
        details = event.details if isinstance(event.details, dict) else {}
        before, after = details.get("before") or {}, details.get("after") or {}
        after_auto = str(after.get("categoryId") or "") in auto_root_ids[owner] and not after.get("parentTaskId")
        if event.action == "timeline_remove":
            # Old removal explicitly returned the final occurrence to intake.
            # A previous manual move must not make that deleted position live.
            if after_auto:
                manual[owner].discard(int(value))
        elif (event.action == "timeline_move" and after_auto
              and str(before.get("categoryId") or "") == str(after.get("categoryId") or "")
              and not before.get("parentTaskId")):
            # Reordering a generated inbox leaf did not arrange it in a view.
            continue
        else:
            manual[owner].add(int(value))
    for version in versions:
        rows, state = todo_timeline._state(version.owner_user_id, version.effective_date,
                                           version, daily=version.date_only)
        parents = daily_arrangements.live_parents(rows, state)
        children = set(parents.values())
        auto_roots = {("category", row.pk) for row in rows
                      if row.default_role in AUTO_ROLES and not row.content_task_id}
        # A category-backed occurrence is explicit, including older label
        # presentation of task content. Never infer that it was auto-created.
        for row in rows:
            if row.content_task_id in by_id:
                protected[row.content_task_id].append({"kind": "category", "versionId": version.pk,
                                                       "categoryId": row.pk})
        for pk, placement in state.placements.items():
            if pk not in by_id or placement.get("hidden"):
                continue
            task = by_id[pk]
            ref = ("task", pk)
            own_memo = bool(task.source_view_id and task.source_view.key == "memo"
                            and task.original_todo_category_id
                            and str(task.source_user_id) == str(version.owner_user_id))
            automatic = (not version.date_only and parents.get(ref) in auto_roots
                         and ref not in children and "isOriginal" not in placement
                         and not placement.get("retainInOther")
                         and str(task.personal_work_owner_id or "") != str(version.owner_user_id)
                         and not own_memo and pk not in manual[version.owner_user_id])
            evidence = {"kind": "automatic-intake" if automatic else "saved-position",
                        "versionId": version.pk, "owner": version.owner_user_id,
                        "date": version.effective_date.isoformat()}
            (auto_positions if automatic else protected)[pk].append(evidence)
        # A legacy parent may only be encoded by the child. Preserve it even
        # without an explicit placement, instead of detaching a real branch.
        for kind, pk in children:
            if kind == "task" and pk in by_id:
                protected[pk].append({"kind": "saved-child", "versionId": version.pk})

    pools = list(TaskPoolState.objects.order_by("pk"))
    for pool in pools:
        for row in pool.categories:
            for field in ("contentTaskId", "parentTaskId"):
                key = str(row.get(field) or "")
                if key.isdigit() and int(key) in by_id:
                    protected[int(key)].append({"kind": "parked", "poolId": pool.pk})
    candidates = []
    for task in tasks:
        # No position alone is insufficient: require positive deletion evidence.
        deleted_original = bool(task.original_node_id and task.original_node.is_deleted)
        deleted_source = bool(task.source_view_id and not task.source_view.key and task.source_view.is_deleted)
        if (deleted_original or deleted_source) and not protected[task.pk]:
            candidates.append(task)
    keys = {str(task.pk) for task in candidates}
    affected = [version for version in versions if
                keys.intersection(version.task_placements) or keys.intersection(version.assignments)
                or any(str(row.get(field) or "") in keys for row in version.categories
                       for field in ("contentTaskId", "parentTaskId"))]
    # Entire evidence is hashed so new ordinary positions/manual events/parked
    # branches or assignment changes invalidate a preview. The workspace lock
    # serializes normal mutations with apply's fresh plan.
    basis = {
        "tasks": list(TaskItem.objects.filter(is_task=True, is_deleted=False).order_by("pk").values()),
        "nodes": list(TaskTreeNode.objects.filter(task_id__in=by_id).order_by("pk").values()),
        "views": list(TaskUserView.objects.order_by("pk").values()),
        "versions": list(TaskTodoTimelineVersion.objects.filter(is_archived=False).order_by("pk").values()),
        "pools": list(TaskPoolState.objects.order_by("pk").values()),
        "manualHistory": [{"id": row.pk, "nodeId": row.node_id, "details": row.details} for row in history_rows],
        "candidateIds": [task.pk for task in candidates],
    }
    report = {"taskCount": len(candidates), "taskIds": [task.pk for task in candidates],
              "planDigest": digest(basis), "affectedVersionIds": [version.pk for version in affected],
              "tasks": [{"id": task.pk, "title": task.content, "creator": task.created_by_name,
                         "sourceScope": task.source_scope, "sourceViewId": task.source_view_id,
                         "originalNodeId": task.original_node_id, "version": task.version,
                         "automaticPositions": auto_positions[task.pk]} for task in candidates],
              "protectedDeletedOriginals": [{"id": task.pk, "title": task.content,
                                             "reasons": protected[task.pk]} for task in tasks
                                            if task.original_node_id and task.original_node.is_deleted
                                            and protected[task.pk]]}
    return report, candidates, affected


class Command(BaseCommand):
    help = "Preview or explicitly retire legacy tasks without any genuine saved position."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--expected-plan", default="")
        parser.add_argument("--expected-ids", default="")

    def handle(self, *args, **options):
        apply = options["apply"]
        with transaction.atomic():
            if not apply and connection.vendor == "postgresql":
                with connection.cursor() as cursor:
                    cursor.execute("SET TRANSACTION READ ONLY")
            workspace = (TaskWorkspace.objects.select_for_update() if apply else TaskWorkspace.objects).first()
            if workspace is None:
                raise CommandError("No workspace exists")
            report, tasks, affected = build_plan()
            report.update(apply=apply, changed=False)
            if apply and tasks:
                expected = ",".join(str(pk) for pk in report["taskIds"])
                if options["expected_plan"] != report["planDigest"] or options["expected_ids"] != expected:
                    raise CommandError("Missing or changed reviewed digest/task IDs; obtain a fresh preview")
                ids = {task.pk for task in tasks}
                before = list(TaskItem.objects.filter(pk__in=ids).order_by("pk").values())
                dated = delete_todo_positions_many(ids)
                histories = []
                for task in tasks:
                    task.is_deleted = True
                    task.version += 1
                    task.actor_user_id = ACTOR
                    task.save(update_fields=["is_deleted", "version", "actor_user_id", "updated_at"])
                    history = TaskHistoryLog.objects.create(
                        target_type="task", target_id=str(task.pk), target_name=task.content[:255],
                        action="unplaced_task_cleaned", action_label="清理无实际位置遗留任务",
                        actor_user_id=ACTOR, actor_name="用户授权的数据清理",
                        summary="原节点已删除且没有真实视图位置，清理任务及旧自动收纳；保留历史和附件",
                        details=json_value({"before": next(row for row in before if row["id"] == task.pk),
                            "versionAfter": task.version, "planDigest": report["planDigest"],
                            "automaticPositions": next(row["automaticPositions"] for row in report["tasks"]
                                                       if row["id"] == task.pk),
                            "affectedVersions": [{"id": row["id"], "versionAfter": row["versionAfter"]} for row in dated]}))
                    histories.append(history.pk)
                if TaskItem.objects.filter(pk__in=ids, is_deleted=False).exists():
                    raise CommandError("Post-cleanup verification failed")
                report.update(changed=True, historyIds=histories,
                              revision=api.bump_workspace_revision(workspace, actor_id=ACTOR))
            self.stdout.write(json.dumps(report, ensure_ascii=False, cls=DjangoJSONEncoder))


if __name__ == "__main__":
    import sys
    Command().run_from_argv(["manage.py", "cleanup_unplaced_tasks", *sys.argv[1:]])
