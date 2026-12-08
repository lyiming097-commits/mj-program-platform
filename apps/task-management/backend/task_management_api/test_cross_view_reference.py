from datetime import date, datetime, timedelta, timezone as dt_timezone
import uuid
from unittest.mock import patch

from django.test import TestCase

from . import daily_arrangements, task_views as api, todo_timeline
from .models import TaskItem, TaskTreeNode, TaskTodoCategory, TaskTodoTimelineVersion, TaskCompanyTreePermission, TaskAssignee
from .personal_master_tree import visible_master_task_ids
from . import test_mixed_text_tree as fixtures


class CrossViewReferenceTests(TestCase):
    day = date(2026, 11, 7)
    owner = "admin-1"

    def setUp(self):
        self.fixture = fixtures.MixedTextTreeTests()
        self.fixture.setUp()
        self.clock = patch("django.utils.timezone.localdate", return_value=self.day)
        self.clock.start()
        self.addCleanup(self.clock.stop)
        daily_arrangements.ensure_current(self.owner, today=self.day, enable=True)
        self.parent = self.fixture.make_node("部门原任务")
        self.label = TaskTreeNode.objects.create(task=api._new_label_content("分支说明", ("company", None, "", None), self.owner),
            parent_node=self.parent, tree_scope="company", display_type="label")
        self.child = self.fixture.make_node("已完成下级", parent_node=self.label)
        self.child.task.workflow_stage = "completed"
        self.child.task.save()

    def spec(self, day=None, *, daily=True, target=None):
        day = day or self.day
        _, state = todo_timeline.state_for_date(self.owner, day, daily=daily)
        return {"effectiveDate": day.isoformat(), "dailyArrangement": daily, **state.revision,
                **({"target": target} if target else {})}

    def sources(self, nodes):
        return [{"kind": "task", "id": str(row.pk), "sourceTreeKey": "company", "nodeVersion": row.version} for row in nodes]

    def send(self, payload, **identity):
        response = api.tree_nodes_batch_transfer(self.fixture.request("post", "/tree-nodes/batch-transfer", {
            "mode": "copy", "copyBehavior": "reference", "includeDescendants": True, **payload}, **identity))
        return response, self.fixture.payload(response)

    def import_branch(self, *, daily=True, target=None):
        response, data = self.send({"sources": self.sources([self.parent]),
            "targetTimeline": self.spec(daily=daily, target=target or {"kind": "day"})})
        self.assertEqual(response.status_code, 200, data)
        return data

    def test_import_retains_tasks_and_source_tree_and_carries_complete_subtree(self):
        tasks = list(TaskItem.objects.values())
        nodes = list(TaskTreeNode.objects.values())
        self.import_branch()
        rows, state = todo_timeline.state_for_date(self.owner, self.day, daily=True)
        self.assertEqual(len(rows), 3)
        self.assertEqual({row.content_task_id for row in rows if row.display_type == "task"}, {self.parent.task_id, self.child.task_id})
        self.assertTrue(all(row.is_original is False for row in rows))
        by_title = {row.name: row for row in rows}
        self.assertEqual(by_title["分支说明"].parent_id, by_title["部门原任务"].pk)
        self.assertEqual(by_title["已完成下级"].parent_id, by_title["分支说明"].pk)
        self.assertEqual(tasks, list(TaskItem.objects.values()))
        self.assertEqual(nodes, list(TaskTreeNode.objects.values()))
        visible = visible_master_task_ids(self.owner, list(TaskItem.objects.filter(is_task=True)), rows, state)
        self.assertEqual(visible, {self.parent.task_id, self.child.task_id})
        daily_arrangements.ensure_current(self.owner, today=self.day + timedelta(days=1))
        rows, state = todo_timeline.state_for_date(self.owner, self.day + timedelta(days=1), daily=True)
        self.assertEqual(set(daily_arrangements.content_map(rows, state).values()), visible)
        self.assertEqual(nodes, list(TaskTreeNode.objects.values()))

    def test_export_daily_branch_creates_references_and_independent_labels(self):
        imported = self.import_branch()
        before = list(TaskTodoTimelineVersion.objects.values())
        response, data = self.send({"sourceTimeline": self.spec(), "sources": imported["roots"],
            "treeScope": "company", "destinationNodeVersions": {}})
        self.assertEqual(response.status_code, 200, data)
        root = TaskTreeNode.objects.get(pk=data["roots"][0]["id"])
        label = TaskTreeNode.objects.get(parent_node=root)
        child = TaskTreeNode.objects.get(parent_node=label)
        self.assertEqual((root.task_id, child.task_id), (self.parent.task_id, self.child.task_id))
        self.assertFalse(label.task.is_task)
        self.assertNotEqual(label.task_id, self.label.task_id)
        self.assertEqual(TaskItem.objects.filter(is_task=True).count(), 2)
        self.assertEqual(before, list(TaskTodoTimelineVersion.objects.values()))

    def test_saved_reference_survives_real_workspace_reload(self):
        self.import_branch()
        response = api.workspace(self.fixture.request("get",
            "/workspace?view=personal_work&dailyArrangements=1&unifiedPersonalTree=1"))
        data = self.fixture.payload(response)
        self.assertEqual(response.status_code, 200, data)
        self.assertTrue(data["crossViewReferences"])
        self.assertIn(str(self.parent.task_id), data["todoTaskIds"])
        today = next(row for row in data["todoTimelineVersions"] if row["effectiveDate"] == self.day.isoformat())
        self.assertEqual(len(today["categories"]), 3)
        self.assertTrue(all(row["isOriginal"] is False for row in today["categories"]))

    def test_reference_current_omits_descendants(self):
        response, data = self.send({"sources": self.sources([self.parent]), "includeDescendants": False,
            "targetTimeline": self.spec(target={"kind": "day"})})
        self.assertEqual(response.status_code, 200, data)
        rows, state = todo_timeline.state_for_date(self.owner, self.day, daily=True)
        self.assertEqual([row.content_task_id for row in rows], [self.parent.task_id])

    def test_multiselect_parent_child_is_referenced_once_and_can_insert_before(self):
        first = self.import_branch()
        response, data = self.send({"sources": self.sources([self.parent, self.child]), "placement": "before",
            "targetTimeline": self.spec(target=first["roots"][0])})
        self.assertEqual(response.status_code, 200, data)
        rows, state = todo_timeline.state_for_date(self.owner, self.day, daily=True)
        self.assertEqual(len(rows), 6)
        roots = sorted((row for row in rows if row.parent_id is None), key=lambda row: row.sort_order)
        self.assertEqual(str(roots[0].pk), data["roots"][0]["id"])

    def test_import_into_unrelated_task_parent_is_not_hidden_and_collection_keeps_reference(self):
        first = self.import_branch(daily=False)
        rows, state = todo_timeline.state_for_date(self.owner, self.day)
        visible = visible_master_task_ids(self.owner, list(TaskItem.objects.filter(is_task=True)), rows, state)
        self.assertEqual(visible, {self.parent.task_id, self.child.task_id})
        other = self.fixture.make_node("另外的外部任务")
        response, data = self.send({"sources": self.sources([other]),
            "targetTimeline": self.spec(daily=False, target=first["roots"][0])})
        self.assertEqual(response.status_code, 200, data)

    def test_stale_source_or_target_rolls_back(self):
        for change in ("source", "target"):
            payload = {"sources": self.sources([self.parent]), "targetTimeline": self.spec(target={"kind": "day"})}
            if change == "source":
                payload["sources"][0]["nodeVersion"] = 100
            else:
                payload["targetTimeline"]["baseVersion"] = 100
            before = list(TaskTodoTimelineVersion.objects.values())
            identities = TaskTodoCategory.objects.count()
            response, _ = self.send(payload)
            self.assertEqual(response.status_code, 409)
            self.assertEqual(before, list(TaskTodoTimelineVersion.objects.values()))
            self.assertEqual(identities, TaskTodoCategory.objects.count())

    def test_repeated_task_references_are_allowed_but_real_node_cycles_are_atomic(self):
        first = self.import_branch()
        response, nested = self.send({"sources": self.sources([self.parent]),
            "targetTimeline": self.spec(target=first["roots"][0])})
        self.assertEqual(response.status_code, 200, nested)
        categories, _ = todo_timeline.state_for_date(self.owner, self.day, daily=True)
        nested_root = next(row for row in categories if str(row.pk) == nested["roots"][0]["id"])
        self.assertEqual(str(nested_root.parent_id), first["roots"][0]["id"])
        self.assertEqual(nested_root.content_task_id, self.parent.task_id)
        self.assertNotEqual(nested["roots"][0]["id"], first["roots"][0]["id"])
        self.assertEqual(TaskItem.objects.filter(is_task=True).count(), 2)
        response, exported = self.send({"sources": first["roots"], "sourceTimeline": self.spec(),
            "treeScope": "company", "parentNodeId": str(self.child.pk),
            "destinationNodeVersions": {str(self.child.pk): self.child.version}})
        self.assertEqual(response.status_code, 200, exported)
        exported_root = TaskTreeNode.objects.get(pk=exported["roots"][0]["id"])
        self.assertEqual(exported_root.parent_node_id, self.child.pk)
        self.assertEqual(exported_root.task_id, self.parent.task_id)
        self.assertEqual(TaskItem.objects.filter(is_task=True).count(), 2)
        self.assertEqual(TaskTreeNode.objects.count(), 9)

        before = list(TaskTodoTimelineVersion.objects.values())
        before_nodes = list(TaskTreeNode.objects.values())
        response, body = self.send({"mode": "move", "sources": self.sources([self.parent]),
            "treeScope": "company", "parentNodeId": str(self.child.pk),
            "destinationNodeVersions": {str(self.child.pk): self.child.version}})
        self.assertEqual(response.status_code, 400, body)
        self.assertEqual(body["code"], "TASK_NODE_CYCLE")
        self.assertEqual(before, list(TaskTodoTimelineVersion.objects.values()))
        self.assertEqual(before_nodes, list(TaskTreeNode.objects.values()))

    def test_private_owner_cannot_be_overridden(self):
        response, _ = self.send({"sources": self.sources([self.parent]),
            "targetTimeline": {**self.spec(target={"kind": "day"}), "userId": "owner-1"}})
        self.assertEqual(response.status_code, 403)

    def test_readable_source_does_not_require_move_permission_and_revocation_blocks(self):
        self.owner = "viewer-1"
        daily_arrangements.ensure_current(self.owner, today=self.day, enable=True)
        rule = TaskCompanyTreePermission.objects.create(scope_type="employee", target_id=self.owner, permission_level="view")
        payload = {"sources": self.sources([self.parent]), "targetTimeline": self.spec(target={"kind": "day"})}
        response, data = self.send(payload, user_id=self.owner, system_admin=False)
        self.assertEqual(response.status_code, 200, data)
        payload["targetTimeline"] = self.spec(target={"kind": "day"})
        rule.delete()
        before = list(TaskTodoTimelineVersion.objects.values())
        response, _ = self.send(payload, user_id=self.owner, system_admin=False)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(before, list(TaskTodoTimelineVersion.objects.values()))

    def test_readonly_tree_cannot_receive_reference(self):
        self.owner = "viewer-1"
        daily_arrangements.ensure_current(self.owner, today=self.day, enable=True)
        TaskCompanyTreePermission.objects.create(scope_type="employee", target_id=self.owner, permission_level="view")
        response, data = self.send({"sources": self.sources([self.parent]),
            "targetTimeline": self.spec(target={"kind": "day"})}, user_id=self.owner, system_admin=False)
        self.assertEqual(response.status_code, 200, data)
        response, data = self.send({"sources": data["roots"], "sourceTimeline": self.spec(),
            "treeScope": "company", "destinationNodeVersions": {}}, user_id=self.owner, system_admin=False)
        self.assertEqual(response.status_code, 403, data)
        self.assertEqual(TaskTreeNode.objects.count(), 3)

    def inbox_payload(self, *, self_created=False):
        task = self.parent.task
        TaskItem.objects.filter(pk=task.pk).update(created_by_user_id=self.owner if self_created else "owner-1",
            assignee_user_id=self.owner)
        row = TaskAssignee.objects.create(task=task, user_id=self.owner)
        TaskAssignee.objects.filter(pk=row.pk).update(created_at=datetime.combine(self.day, datetime.min.time(), dt_timezone.utc))
        return {"sourceInbox": {"userId": self.owner}, "includeDescendants": False,
            "sources": [{"kind": "task", "id": str(task.pk), "effectiveDate": self.day.isoformat()}],
            "targetTimeline": self.spec(target={"kind": "day"})}

    def test_inbox_creates_only_reference_and_repeated_drops_append(self):
        payload = self.inbox_payload()
        before_tasks, before_nodes = list(TaskItem.objects.values()), list(TaskTreeNode.objects.values())
        for _ in range(2):
            payload["targetTimeline"] = self.spec(target={"kind": "day"})
            response, data = self.send(payload)
            self.assertEqual(response.status_code, 200, data)
        rows, state = todo_timeline.state_for_date(self.owner, self.day, daily=True)
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(row.content_task_id == self.parent.task_id and row.is_original is False for row in rows))
        self.assertEqual(before_tasks, list(TaskItem.objects.values()))
        self.assertEqual(before_nodes, list(TaskTreeNode.objects.values()))
        daily_arrangements.ensure_current(self.owner, today=self.day + timedelta(days=1))
        self.assertEqual(len(todo_timeline.state_for_date(self.owner, self.day + timedelta(days=1), daily=True)[0]), 2)
        self.assertFalse(todo_timeline.state_for_date(self.owner, self.day, daily=True)[0])

    def test_self_assigned_inbox_task_can_be_referenced_into_future_date(self):
        payload = self.inbox_payload(self_created=True)
        future = self.day + timedelta(days=4)
        payload["targetTimeline"] = self.spec(future, target={"kind": "day"})
        response, data = self.send(payload)
        self.assertEqual(response.status_code, 200, data)
        rows, _ = todo_timeline.state_for_date(self.owner, future, daily=True)
        self.assertEqual(len(rows), 1)
        self.assertFalse(rows[0].is_original)
        self.assertFalse(todo_timeline.state_for_date(self.owner, self.day, daily=True)[0])

    def test_inbox_rejects_stale_assignment_date_identity_and_destination(self):
        payload = self.inbox_payload()
        from copy import deepcopy
        variants = []
        bad = deepcopy(payload); bad["sources"][0]["effectiveDate"] = (self.day - timedelta(days=1)).isoformat(); variants.append((bad, 409))
        bad = deepcopy(payload); bad["sourceInbox"]["userId"] = "owner-1"; variants.append((bad, 403))
        bad = deepcopy(payload); bad["targetTimeline"]["baseVersion"] = 999; variants.append((bad, 409))
        bad = deepcopy(payload); bad["targetTimeline"]["dailyArrangement"] = False; variants.append((bad, 400))
        bad = deepcopy(payload); bad["targetTimeline"] = []; variants.append((bad, 400))
        bad = deepcopy(payload); bad["sources"][0]["id"] = str(self.child.task_id); variants.append((bad, 409))
        before = list(TaskTodoTimelineVersion.objects.values())
        for bad, status in variants:
            response, data = self.send(bad)
            self.assertEqual(response.status_code, status, data)
            self.assertEqual(before, list(TaskTodoTimelineVersion.objects.values()))
        TaskAssignee.objects.filter(task=self.parent.task).update(user_id="owner-1")
        response, data = self.send(payload)
        self.assertEqual(response.status_code, 409, data)

    def test_inbox_queue_retries_once_but_new_command_can_append_again(self):
        from .tree_operations import tree_operation
        payload = {"mode": "copy", "copyBehavior": "reference", **self.inbox_payload(),
            "revision": str(self.fixture.workspace.revision), "orgRevision": "17"}
        body = {"operationId": str(uuid.uuid4()), "route": "tree-nodes/batch-transfer", "payload": payload}
        for _ in range(2):
            response = tree_operation(self.fixture.request("post", "/tree-operations", body))
            self.assertEqual(response.status_code, 200, response.content)
        self.assertTrue(self.fixture.payload(response)["replayed"])
        self.assertEqual(len(todo_timeline.state_for_date(self.owner, self.day, daily=True)[0]), 1)
        payload["targetTimeline"] = self.spec(target={"kind": "day"})
        self.fixture.workspace.refresh_from_db()
        payload["revision"] = str(self.fixture.workspace.revision)
        body["operationId"] = str(uuid.uuid4())
        response = tree_operation(self.fixture.request("post", "/tree-operations", body))
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(len(todo_timeline.state_for_date(self.owner, self.day, daily=True)[0]), 2)
