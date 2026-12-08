"""Offline rehearsal only. Refuse any database except task_rehearsal@127.0.0.1."""
import importlib.util
import io
import json
from datetime import date
from unittest.mock import patch

from django.apps import apps
from django.conf import settings
from django.core.management.base import CommandError
from django.db import transaction
from task_management_api.models import (
    TaskHistoryLog, TaskItem, TaskPoolState, TaskTodoTimelineVersion, TaskTreeNode,
)


assert settings.DATABASES["default"]["NAME"] == "task_rehearsal"
assert settings.DATABASES["default"]["HOST"] == "127.0.0.1"
spec = importlib.util.spec_from_file_location("reviewed_cleanup", "/review/cleanup_unplaced_tasks.py")
cleanup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cleanup)
EXPECTED = [20, 22, 23, 24, 25, 27, 28, 29, 32, 152, 210, 650, 716, 717, 721, 735, 790, 791]


def snapshot():
    return {model._meta.db_table: cleanup.digest(list(model.objects.order_by("pk").values()))
            for model in apps.get_app_config("task_management_api").get_models()}


def run(**options):
    output = io.StringIO()
    cleanup.Command(stdout=output).handle(apply=options.get("apply", False),
        expected_plan=options.get("expected_plan", ""), expected_ids=options.get("expected_ids", ""))
    return json.loads(output.getvalue())


def rejected(**options):
    before = snapshot()
    try:
        run(**options)
    except CommandError:
        pass
    else:
        raise AssertionError("Unsafe apply was not rejected")
    assert snapshot() == before


checks = []
before = snapshot()
preview = run()
assert preview["taskIds"] == EXPECTED, preview["taskIds"]
assert snapshot() == before
checks.append("read-only preview and exact 18 task IDs")
rejected(apply=True)
rejected(apply=True, expected_plan="wrong", expected_ids=",".join(map(str, EXPECTED)))
rejected(apply=True, expected_plan=preview["planDigest"], expected_ids="23")
checks.append("missing/wrong hash or IDs rejected without writes")


def protects(name, mutation):
    with transaction.atomic():
        mutation()
        assert 23 not in cleanup.build_plan()[0]["taskIds"], name
        transaction.set_rollback(True)
    assert snapshot() == before, name
    checks.append(name)


def alter_placement(**values):
    version = TaskTodoTimelineVersion.objects.get(pk=70)
    version.task_placements["23"].update(values)
    version.save(update_fields=["task_placements"])


protects("surviving ordinary person node protected", lambda: TaskTreeNode.objects.create(
    task_id=23, tree_scope="person", tree_user_id="test-owner"))
protects("explicit reference protected", lambda: alter_placement(isOriginal=False))
protects("retained branch protected", lambda: alter_placement(retainInOther=True))
protects("manual move evidence protected", lambda: TaskHistoryLog.objects.create(
    target_type="task", target_id="23", node_id="timeline:task:23", action="timeline_move",
    details={"ownerUserId": "01333608525827896521", "after": {"categoryId": "not-automatic"}}))
protects("task pool parked branch protected", lambda: TaskPoolState.objects.create(
    owner_user_id="rehearsal-pool", categories=[{"id": "999999", "contentTaskId": "23"}]))
protects("saved date occurrence protected", lambda: TaskTodoTimelineVersion.objects.create(
    owner_user_id="rehearsal-date", effective_date=date(2026, 11, 12), date_only=True,
    categories=[{"id": "999999", "name": "saved", "contentTaskId": "23", "displayType": "task"}]))
protects("legacy assignment protected", lambda: TaskTodoTimelineVersion.objects.create(
    owner_user_id="rehearsal-legacy", effective_date=date(2026, 11, 12), date_only=True,
    categories=[{"id": "999999", "name": "saved"}], assignments={"23": "999999"}))
protects("saved child protects implicit parent", lambda: TaskTodoTimelineVersion.objects.create(
    owner_user_id="rehearsal-parent", effective_date=date(2026, 11, 12), date_only=True,
    categories=[{"id": "999999", "name": "child", "parentTaskId": "23"}]))
protects("legacy live child protected", lambda: TaskItem.objects.filter(pk=16).update(parent_id=23))
protects("restored original protected", lambda: TaskTreeNode.objects.filter(pk=99).update(is_deleted=False))

with transaction.atomic():
    unknown = TaskItem.objects.create(content="no position is not deletion proof", origin_scope="company",
                                      tree_scope="company", origin_user_id="rehearsal")
    assert unknown.pk not in cleanup.build_plan()[0]["taskIds"]
    transaction.set_rollback(True)
checks.append("no deletion evidence protected")

# Any newly saved structure invalidates the previously reviewed plan.
with transaction.atomic():
    TaskTodoTimelineVersion.objects.create(owner_user_id="rehearsal-changed", effective_date=date(2026, 11, 12))
    rejected(apply=True, expected_plan=preview["planDigest"], expected_ids=",".join(map(str, EXPECTED)))
    transaction.set_rollback(True)
checks.append("changed structure rejects stale preview")

try:
    with patch.object(cleanup.api, "bump_workspace_revision", side_effect=RuntimeError("injected failure")):
        run(apply=True, expected_plan=preview["planDigest"], expected_ids=",".join(map(str, EXPECTED)))
except RuntimeError:
    pass
else:
    raise AssertionError("Injected failure did not execute")
assert snapshot() == before
checks.append("failure after soft delete rolls back tasks, dates and audit")

before_tasks = {row["id"]: row for row in TaskItem.objects.order_by("pk").values()}
before_versions = {row["id"]: row for row in TaskTodoTimelineVersion.objects.order_by("pk").values()}
applied = run(apply=True, expected_plan=preview["planDigest"], expected_ids=",".join(map(str, EXPECTED)))
assert applied["changed"] and applied["taskIds"] == EXPECTED
assert len(applied["historyIds"]) == len(EXPECTED)
after = snapshot()
allowed = {"task_items", "task_todo_timeline_versions", "task_history_logs", "task_workspaces"}
for table, value in before.items():
    if table not in allowed:
        assert after[table] == value, table
for row in TaskItem.objects.order_by("pk").values():
    original = before_tasks[row["id"]]
    if row["id"] not in EXPECTED:
        assert row == original, row["id"]
    else:
        assert row["is_deleted"] and row["version"] == original["version"] + 1
        for key in row.keys() - {"is_deleted", "version", "actor_user_id", "updated_at"}:
            assert row[key] == original[key], (row["id"], key)
changed_versions = []
for version in TaskTodoTimelineVersion.objects.order_by("pk"):
    row = TaskTodoTimelineVersion.objects.filter(pk=version.pk).values().get()
    if row != before_versions[version.pk]:
        changed_versions.append(version.pk)
        assert not version.is_archived
        keys = {str(pk) for pk in EXPECTED}
        assert not keys.intersection(version.assignments)
        assert not keys.intersection(version.task_placements)
        assert not any(str(item.get(field) or "") in keys for item in version.categories
                       for field in ("contentTaskId", "parentTaskId"))
assert changed_versions == preview["affectedVersionIds"], changed_versions
checks.append("exact apply; unrelated tasks, nodes, pools, views, files, processes and archived snapshots unchanged")
after_apply = snapshot()
assert run()["taskCount"] == 0
assert run(apply=True)["changed"] is False
assert snapshot() == after_apply
checks.append("idempotent repeated preview/apply")
print(json.dumps({"ok": True, "checks": checks, "checkCount": len(checks), "taskIds": EXPECTED,
    "planDigest": preview["planDigest"], "changedVersions": changed_versions,
    "historyIds": applied["historyIds"]}, ensure_ascii=False))
