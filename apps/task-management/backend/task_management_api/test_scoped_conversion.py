"""Unrelated writers cannot block guarded conversion or batch content edits."""
from datetime import date
from unittest.mock import patch

from django.test import TestCase

from . import task_views as api, tests as helpers, todo_daily, todo_timeline
from .models import TaskItem, TaskTreeNode, TaskWorkspace
from .node_selection_actions import convert_selected_nodes, update_selected_tasks
from .todo_node_actions import todo_node_actions


class ScopedConversionTests(TestCase):
    day = date(2026, 11, 9)

    def setUp(self):
        clock = patch("django.utils.timezone.localdate", return_value=self.day)
        clock.start()
        self.addCleanup(clock.stop)
        self.fx = helpers.TaskDomainTests()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)

    def create(self, *, daily=False, user="admin-1", label=False):
        payload = {"content": "新建节点", "originScope": "person", "treeScope": "person",
            "treeUserId": user, "parentNodeId": None, "categoryId": None,
            "assigneeUserIds": [user], "recipients": [{"type": "employee", "id": user}],
            "displayType": "label" if label else "task"}
        if daily:
            todo_daily.ensure_current(user, today=self.day, enable_daily=True)
            _, state = todo_timeline.state_for_date(user, self.day, daily=True)
            payload.update(todoTimelineDate=self.day.isoformat(), todoTimelineParentDay=True,
                todoTimelineRevision={**state.revision, "dailyArrangement": True})
        response = api.tasks_collection(self.fx.request("post", "/api/task-management/tasks", payload, user_id=user))
        self.assertEqual(response.status_code, 201, response.content)
        return self.fx.payload(response)

    def context(self, created):
        return {"revision": created["revision"], "orgRevision": created["orgRevision"],
            "taskVersions": {created["item"]["id"]: created["item"]["version"]}}

    def convert(self, created, **overrides):
        pk = int(created["node"]["id"])
        payload = {"displayType": "label", "nodeVersion": created["node"]["version"],
            **self.context(created), **overrides}
        return api.task_node_presentation(self.fx.request("patch", f"/task-nodes/{pk}/presentation", payload), pk)

    def edit(self, created):
        pk = int(created["item"]["id"])
        response = api.task_item(self.fx.request("patch", f"/tasks/{pk}", {"content": "确实修改了内容"}), pk)
        self.assertEqual(response.status_code, 200, response.content)

    def assert_code(self, response, code, status=409):
        self.assertEqual(response.status_code, status, response.content)
        self.assertEqual(self.fx.payload(response)["code"], code)

    def batch_convert(self, rows):
        return convert_selected_nodes(self.fx.request("post", "/tree-nodes/batch-presentation", {
            "sources": [{"kind": "task", "id": row["node"]["id"], "nodeVersion": row["node"]["version"],
                "sourceTreeKey": "person:admin-1"} for row in rows], "displayType": "label",
            **self.context(rows[0]), "taskVersions": {row["item"]["id"]: row["item"]["version"] for row in rows}}))

    def batch_edit(self, rows):
        return update_selected_tasks(self.fx.request("post", "/tasks/batch-update", {
            "tasks": [{"id": row["item"]["id"], "version": row["item"]["version"]} for row in rows],
            "changes": {"startDate": "2026-11-10"}, "revision": rows[0]["revision"], "orgRevision": "17"}))

    def daily_payload(self, created):
        _, state = todo_timeline.state_for_date("admin-1", self.day, daily=True)
        return {"action": "convert", "displayType": "label", "effectiveDate": self.day.isoformat(),
            "dailyArrangement": True, "sources": [{"kind": "task", "id": created["item"]["id"]}],
            **state.revision, **self.context(created)}

    def daily_convert(self, payload):
        return todo_node_actions(self.fx.request("post", "/todo-timeline/nodes/actions", payload))

    def test_new_task_and_label_convert_after_unrelated_other_user_write(self):
        for label in [False, True]:
            created = self.create(label=label)
            self.create(user="member-1")
            response = self.convert(created, displayType="task" if label else "label")
            self.assertEqual(response.status_code, 200, response.content)

    def test_conversion_rejects_real_content_change_without_mutation(self):
        created = self.create()
        self.edit(created)
        before = list(TaskTreeNode.objects.values())
        self.assert_code(self.convert(created), "TASK_VERSION_CONFLICT")
        self.assertEqual(list(TaskTreeNode.objects.values()), before)
        self.assertEqual(TaskItem.objects.get(pk=created["item"]["id"]).content, "确实修改了内容")

    def test_conversion_rejects_node_moved(self):
        created = self.create()
        TaskTreeNode.objects.filter(pk=created["node"]["id"]).update(version=2)
        self.assert_code(self.convert(created), "TASK_NODE_VERSION_CONFLICT")

    def test_exact_task_identity_set_required(self):
        created = self.create()
        self.create(user="member-1")
        for values in [{}, {"999999": 1}, {created["item"]["id"]: 1, "999999": 1}]:
            self.assert_code(self.convert(created, taskVersions=values), "CONVERSION_TARGET_CONFLICT")

    def test_legacy_client_retains_strict_workspace_guard(self):
        created = self.create()
        self.create(user="member-1")
        pk = int(created["node"]["id"])
        payload = {"displayType": "label", "nodeVersion": created["node"]["version"],
            "revision": created["revision"], "orgRevision": "17"}
        response = api.task_node_presentation(self.fx.request("patch", f"/task-nodes/{pk}/presentation", payload), pk)
        self.assert_code(response, "REVISION_CONFLICT")

    def test_invalid_guard_is_not_a_bypass(self):
        created = self.create()
        for values in [None, [], {"1": True}, {"1": 0}, {"01": 1}, {"1": "9" * 5000}, {"9" * 5000: 1}]:
            self.assert_code(self.convert(created, taskVersions=values), "INVALID_CONVERSION_VERSIONS", 400)

    def test_batch_conversion_allows_unrelated_writes(self):
        rows = [self.create(), self.create()]
        self.create(user="member-1")
        response = self.batch_convert(rows)
        self.assertEqual(response.status_code, 200, response.content)

    def test_batch_conversion_one_conflict_rolls_back_all(self):
        rows = [self.create(), self.create()]
        self.edit(rows[1])
        before = list(TaskTreeNode.objects.values())
        self.assert_code(self.batch_convert(rows), "TASK_VERSION_CONFLICT")
        self.assertEqual(list(TaskTreeNode.objects.values()), before)

    def test_batch_content_allows_unrelated_writes_but_blocks_real_conflicts(self):
        rows = [self.create(), self.create()]
        self.create(user="member-1")
        response = self.batch_edit(rows)
        self.assertEqual(response.status_code, 200, response.content)
        before = list(TaskItem.objects.values())
        self.assert_code(self.batch_edit(rows), "TASK_VERSION_CONFLICT")
        self.assertEqual(list(TaskItem.objects.values()), before)

    def test_daily_conversion_ignores_unrelated_workspace_change(self):
        created = self.create(daily=True)
        payload = self.daily_payload(created)
        self.create(user="member-1")
        response = self.daily_convert(payload)
        self.assertEqual(response.status_code, 200, response.content)

    def test_daily_conversion_checks_content_version(self):
        created = self.create(daily=True)
        payload = self.daily_payload(created)
        self.edit(created)
        self.assert_code(self.daily_convert(payload), "TASK_VERSION_CONFLICT")

    def test_daily_conversion_checks_date_structure(self):
        created = self.create(daily=True)
        payload = self.daily_payload(created)
        self.create(daily=True)
        self.assert_code(self.daily_convert(payload), "TODO_TIMELINE_CONFLICT")

    def test_pure_daily_label_guard_uses_date_structure(self):
        created = self.create(daily=True)
        response = self.daily_convert(self.daily_payload(created))
        self.assertEqual(response.status_code, 200, response.content)
        source = self.fx.payload(response)["roots"][0]
        _, state = todo_timeline.state_for_date("admin-1", self.day, daily=True)
        workspace = TaskWorkspace.objects.get(pk=self.fx.workspace.pk)
        self.create(user="member-1")
        response = self.daily_convert({"action": "convert", "displayType": "task", "sources": [source],
            "effectiveDate": self.day.isoformat(), "dailyArrangement": True, **state.revision,
            "revision": str(workspace.revision), "orgRevision": "17", "taskVersions": {}})
        self.assertEqual(response.status_code, 200, response.content)

    def test_authorization_and_org_guard_are_not_bypassed(self):
        created = self.create()
        self.create(user="member-1")
        with patch.object(api, "can_edit_task", return_value=False):
            self.assert_code(self.convert(created), "NODE_CONVERT_FORBIDDEN", 403)
        self.assert_code(self.convert(created, orgRevision="1"), "ORG_REVISION_CONFLICT")

    def test_global_demotion_keeps_new_children_and_converts_all_references(self):
        created = self.create()
        original = TaskTreeNode.objects.get(pk=created["node"]["id"])
        reference = TaskTreeNode.objects.create(task=original.task, tree_scope="person", tree_user_id="admin-1")
        child = TaskTreeNode.objects.create(task=TaskItem.objects.create(content="新下级"),
            parent_node=original, tree_scope="person", tree_user_id="admin-1")
        self.create(user="member-1")
        response = self.convert(created)
        self.assertEqual(response.status_code, 200, response.content)
        reference.refresh_from_db()
        child.refresh_from_db()
        self.assertEqual(reference.display_type, "label")
        self.assertEqual(child.parent_node_id, original.pk)
