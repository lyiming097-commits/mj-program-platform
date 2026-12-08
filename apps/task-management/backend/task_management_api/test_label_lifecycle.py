from datetime import date
from unittest.mock import patch

from django.test import TestCase

from . import task_views as api, test_mixed_text_tree, test_todo_node_actions, todo_timeline
from .label_lifecycle import active_label_ids
from .models import TaskItem, TaskTreeNode, TaskTodoTimelineVersion, TaskPoolState
from .node_selection_delete import delete_selection
from .task_permissions import TaskDomainError


class LabelLifecycleTests(TestCase):
    def setUp(self):
        self.fixture = test_mixed_text_tree.MixedTextTreeTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)

    def label(self, title="标签"):
        node = self.fixture.make_node(title)
        TaskItem.objects.filter(pk=node.task_id).update(is_task=False, workflow_stage="", original_node_id=None,
            start_date=None, assignee_user_id="", assignee_user_name="")
        node.display_type = "label"
        node.save()
        node.task.refresh_from_db()
        return node

    def remove(self, nodes, mode="selection"):
        if mode == "single":
            return api.task_node_item(self.fixture.request("delete", "/node", {
                "nodeVersion": nodes[0].version}), nodes[0].pk)
        payload = {"sources": [{"kind": "task", "id": str(n.pk), "nodeVersion": n.version,
            "taskVersion": n.task.version, "sourceTreeKey": "company"} for n in nodes]}
        endpoint = delete_selection if mode == "selection" else api.task_nodes_batch_remove
        return endpoint(self.fixture.request("post", "/nodes", payload))

    def undo(self, response):
        return api.undo_last_operation(self.fixture.request("post", "/undo", {
            "token": self.fixture.payload(response)["undo"]["token"]}))

    def test_all_ordinary_delete_paths_retire_last_label_and_undo_restores_children(self):
        for mode in ("single", "selection", "batch"):
            with self.subTest(mode=mode):
                label = self.label(mode)
                child = self.fixture.make_node("未选中下级", parent_node=label)
                response = self.remove([label], mode)
                self.assertEqual(response.status_code, 200, response.content)
                label.task.refresh_from_db(); child.refresh_from_db()
                self.assertTrue(label.task.is_deleted)
                self.assertIsNone(child.parent_node_id)
                self.assertFalse(child.task.is_deleted)
                undone = self.undo(response)
                self.assertEqual(undone.status_code, 200, undone.content)
                label.refresh_from_db(); label.task.refresh_from_db(); child.refresh_from_db()
                self.assertFalse(label.is_deleted)
                self.assertFalse(label.task.is_deleted)
                self.assertEqual(child.parent_node_id, label.pk)

    def test_remaining_ordinary_date_collection_and_pool_positions_preserve_content(self):
        label = self.label()
        other = TaskTreeNode.objects.create(task=label.task, tree_scope="company", display_type="label")
        self.assertEqual(self.remove([label]).status_code, 200)
        label.task.refresh_from_db()
        self.assertFalse(label.task.is_deleted)
        row = {"id": "123", "contentTaskId": str(label.task_id), "displayType": "label"}
        daily = TaskTodoTimelineVersion.objects.create(owner_user_id="owner-1", effective_date=date(2026, 11, 11),
            date_only=True, categories=[row])
        collection = TaskTodoTimelineVersion.objects.create(owner_user_id="owner-1", effective_date=date(2000, 1, 1),
            categories=[row])
        pool = TaskPoolState.objects.create(owner_user_id="owner-1", categories=[row])
        self.assertEqual(self.remove([other]).status_code, 200)
        label.task.refresh_from_db()
        self.assertFalse(label.task.is_deleted)
        for position in (daily, collection, pool):
            self.assertIn(str(label.task_id), active_label_ids([label.task_id]))
            position.delete()
        self.assertNotIn(str(label.task_id), active_label_ids([label.task_id]))

    def test_archived_hidden_and_seen_markers_do_not_keep_label_alive(self):
        label = self.label()
        TaskTodoTimelineVersion.objects.create(owner_user_id="owner-1", effective_date=date(2026, 11, 10),
            is_archived=True, categories=[{"id": "123", "contentTaskId": str(label.task_id)}])
        TaskTodoTimelineVersion.objects.create(owner_user_id="owner-1", effective_date=date(2026, 11, 11),
            task_placements={str(label.task_id): {"hidden": True}})
        TaskPoolState.objects.create(owner_user_id="owner-1", seen_assignments={str(label.task_id): "old"})
        response = self.remove([label])
        self.assertEqual(response.status_code, 200, response.content)
        label.task.refresh_from_db()
        self.assertTrue(label.task.is_deleted)

    def test_legacy_visible_parent_reference_keeps_label_alive(self):
        label = self.label()
        TaskTodoTimelineVersion.objects.create(owner_user_id="owner-1", effective_date=date(2026, 11, 11),
            categories=[{"id": "123", "parentTaskId": str(label.task_id)}])
        response = self.remove([label])
        self.assertEqual(response.status_code, 200, response.content)
        label.task.refresh_from_db()
        self.assertFalse(label.task.is_deleted)

    def test_content_version_conflict_and_permission_loss_roll_back_undo(self):
        for mode in ("single", "selection", "batch"):
            with self.subTest(mode=mode):
                label = self.label(mode)
                response = self.remove([label], mode)
                self.assertEqual(response.status_code, 200, response.content)
                label.task.refresh_from_db()
                version = label.task.version
                TaskItem.objects.filter(pk=label.task_id).update(version=version + 1)
                self.assertEqual(self.undo(response).status_code, 409)
                TaskItem.objects.filter(pk=label.task_id).update(version=version)
                with patch.object(api, "can_remove_task_node", return_value=False):
                    self.assertEqual(self.undo(response).status_code, 403)
                label.refresh_from_db(); label.task.refresh_from_db()
                self.assertTrue(label.is_deleted)
                self.assertTrue(label.task.is_deleted)
                self.assertEqual(label.task.version, version)

    def test_failure_after_cleanup_rolls_back_content_and_position(self):
        label = self.label()
        with patch.object(api, "bump_workspace_revision", side_effect=TaskDomainError("失败", code="TEST")):
            response = self.remove([label])
        self.assertEqual(response.status_code, 400)
        label.refresh_from_db(); label.task.refresh_from_db()
        self.assertFalse(label.is_deleted)
        self.assertFalse(label.task.is_deleted)


class DatedLabelLifecycleTests(TestCase):
    def setUp(self):
        self.fixture = test_todo_node_actions.TodoNodeActionsTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.label = self.fixture.fixture.make_task("共享标签", origin_user_id="member-1",
            personal_work_owner_id="member-1")
        self.label.is_task = False
        self.label.workflow_stage = ""
        self.label.start_date = None
        self.label.save()
        categories, state = todo_timeline.state_for_date("member-1", self.fixture.day)
        target = next(row for row in categories if row.pk == self.fixture.label.pk)
        target.content_task_id = self.label.pk
        target.display_type = "label"
        todo_timeline.save_state("member-1", self.fixture.day, categories, state, "member-1")

    def test_dated_deletion_retires_last_label_and_returns_revision(self):
        response = self.fixture.act("delete", [self.fixture.category_ref()])
        self.assertEqual(response.status_code, 200, response.content)
        self.label.refresh_from_db()
        self.assertTrue(self.label.is_deleted)
        self.assertIn("revision", self.fixture.fixture.payload(response))

    def test_legacy_category_delete_retires_last_label(self):
        _, state = todo_timeline.state_for_date("member-1", self.fixture.day)
        response = api.todo_category_item(self.fixture.fixture.request("delete", "/category", {
            "effectiveDate": self.fixture.day.isoformat(), **state.revision}, user_id="member-1"), self.fixture.label.pk)
        self.assertEqual(response.status_code, 200, response.content)
        self.label.refresh_from_db()
        self.assertTrue(self.label.is_deleted)

    def test_dated_deletion_preserves_label_still_in_ordinary_tree(self):
        TaskTreeNode.objects.create(task=self.label, tree_scope="company", display_type="label")
        response = self.fixture.act("delete", [self.fixture.category_ref()])
        self.assertEqual(response.status_code, 200, response.content)
        self.label.refresh_from_db()
        self.assertFalse(self.label.is_deleted)
