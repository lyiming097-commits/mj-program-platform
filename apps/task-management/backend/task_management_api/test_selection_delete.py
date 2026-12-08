from django.test import TestCase
from unittest.mock import patch

from . import task_views as api
from .models import TaskTreeNode, TaskItem, TaskTodoTimelineVersion
from .node_selection_delete import delete_selection
from .test_mixed_text_tree import MixedTextTreeTests


class SelectionDeleteTests(TestCase):
    def setUp(self):
        self.fixture = MixedTextTreeTests()
        self.fixture.setUp()

    def node(self, title, **kwargs):
        node = self.fixture.make_node(title, **kwargs)
        TaskItem.objects.filter(pk=node.task_id).update(original_node_id=node.pk, source_scope="company")
        node.task.refresh_from_db()
        return node

    def delete(self, nodes, **identity):
        identity.setdefault("user_id", "owner-1")
        return delete_selection(self.fixture.request("post", "/tree-nodes/batch-delete", {
            "sources": [{"kind": "task", "id": str(node.pk), "nodeVersion": node.version,
                "taskVersion": node.task.version, "sourceTreeKey": "company"} for node in nodes],
        }, **identity))

    def test_mixed_selection_deletes_originals_only_and_undo_restores_every_position(self):
        original = self.node("原任务")
        label = self.node("标签", parent_node=original)
        label.display_type = "label"
        label.save()
        survivor = self.node("未选中下级", parent_node=label)
        elsewhere = TaskTreeNode.objects.create(task=original.task, tree_scope="company", sort_order=2)
        another = self.node("保留本体", sort_order=3)
        reference = TaskTreeNode.objects.create(task=another.task, tree_scope="company", sort_order=4)
        snapshot = {n.pk: (n.parent_node_id, n.sort_order, n.is_deleted) for n in TaskTreeNode.objects.all()}
        response = self.delete([original, label, reference, elsewhere])
        self.assertEqual(response.status_code, 200, response.content)
        data = self.fixture.payload(response)
        self.assertEqual(data["deletedTaskIds"], [str(original.task_id)])
        self.assertEqual(set(data["removedNodeIds"]), {str(n.pk) for n in [original, label, reference, elsewhere]})
        self.assertEqual(set(TaskItem.objects.filter(is_deleted=True).values_list("id", flat=True)), {original.task_id})
        survivor.refresh_from_db()
        self.assertIsNone(survivor.parent_node_id)
        self.assertFalse(survivor.is_deleted)
        undo = api.undo_last_operation(self.fixture.request("post", "/undo", {"token": data["undo"]["token"]}, user_id="owner-1"))
        self.assertEqual(undo.status_code, 200, undo.content)
        self.assertEqual({n.pk: (n.parent_node_id, n.sort_order, n.is_deleted) for n in TaskTreeNode.objects.all()}, snapshot)
        self.assertFalse(TaskItem.objects.filter(is_deleted=True).exists())

    def test_two_originals_share_daily_snapshot_and_one_undo_restores_it(self):
        first = self.node("甲")
        second = self.node("乙", parent_node=first)
        version = TaskTodoTimelineVersion.objects.create(owner_user_id="owner-1", effective_date="2026-10-15",
            categories=[{"id": "500", "name": "随任务的标签", "parentTaskId": str(second.task_id)}],
            task_placements={str(first.task_id): {"inDay": True}, str(second.task_id): {"parentTaskId": first.task_id}})
        before = (version.categories, version.task_placements)
        response = self.delete([first, second])
        self.assertEqual(response.status_code, 200, response.content)
        version.refresh_from_db()
        self.assertEqual(version.task_placements, {})
        undo = api.undo_last_operation(self.fixture.request("post", "/undo", {"token": self.fixture.payload(response)["undo"]["token"]}, user_id="owner-1"))
        self.assertEqual(undo.status_code, 200, undo.content)
        version.refresh_from_db()
        self.assertEqual((version.categories, version.task_placements), before)

    def test_stale_task_and_node_versions_and_unauthorized_original_leave_everything(self):
        first, second = self.node("甲"), self.node("乙")
        for model, record in [(TaskTreeNode, second), (TaskItem, second.task)]:
            model.objects.filter(pk=record.pk).update(version=2)
            response = self.delete([first, second])
            self.assertEqual(response.status_code, 409, response.content)
            self.assertFalse(TaskItem.objects.filter(is_deleted=True).exists())
            self.assertFalse(TaskTreeNode.objects.filter(is_deleted=True).exists())
            model.objects.filter(pk=record.pk).update(version=1)
        response = self.delete([first, second], user_id="admin-1", system_admin=True)
        self.assertEqual(response.status_code, 403, response.content)
        self.assertFalse(TaskTreeNode.objects.filter(is_deleted=True).exists())

    def test_failure_after_structure_changes_rolls_back_whole_batch(self):
        first, second = self.node("甲"), self.node("乙")
        from .task_permissions import TaskDomainError
        with patch("task_management_api.node_selection_delete.delete_todo_positions", side_effect=TaskDomainError("冲突", code="TEST_CONFLICT")):
            response = self.delete([first, second])
        self.assertEqual(response.status_code, 400)
        self.assertFalse(TaskItem.objects.filter(is_deleted=True).exists())
        self.assertFalse(TaskTreeNode.objects.filter(is_deleted=True).exists())

    def test_old_remove_endpoint_still_protects_original(self):
        original = self.node("本体")
        response = api.task_nodes_batch_remove(self.fixture.request("post", "/task-nodes/batch-remove", {
            "sources": [{"kind": "task", "id": str(original.pk), "nodeVersion": original.version, "sourceTreeKey": "company"}],
        }))
        self.assertEqual(response.status_code, 409, response.content)
        original.refresh_from_db()
        self.assertFalse(original.is_deleted)
