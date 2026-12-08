from . import task_views
from .models import TaskTreeNode, TaskItem, TaskCompanyTreePermission
from .test_mixed_text_tree import MixedTextTreeTests


class NodeSelectionTests(MixedTextTreeTests):
    def remove_selection(self, nodes, **identity):
        return task_views.task_nodes_batch_remove(self.request("post", "/task-nodes/batch-remove", {
            "sources": [{"kind": "task", "id": str(node.pk), "nodeVersion": node.version,
                         "sourceTreeKey": "company"} for node in nodes],
        }, **identity))

    def test_nested_selection_removes_only_selected_and_one_undo_restores_order(self):
        parent = self.make_node("父", sort_order=1)
        middle = self.make_node("标签", parent_node=parent, sort_order=1)
        child = self.make_node("子", parent_node=middle, sort_order=1)
        survivor = self.make_node("未选中下级", parent_node=child, sort_order=1)
        other = self.make_node("其他分支", sort_order=2)
        other_child = self.make_node("另一分支下级", parent_node=other, sort_order=1)
        # Labels may be removed; original tasks now use the delete endpoint.
        for label in (parent, middle, child, other):
            label.display_type = "label"
            label.save(update_fields=["display_type"])
            TaskItem.objects.filter(pk=label.task_id).update(
                is_task=False, workflow_stage="", pending_action="", start_date=None,
                estimated_completion_date=None, assignee_user_id="", assignee_user_name="",
            )
        reference = TaskTreeNode.objects.create(task=survivor.task, tree_scope="company", sort_order=3)
        before = {node.pk: (node.parent_node_id, node.sort_order) for node in TaskTreeNode.objects.all()}
        response = self.remove_selection([middle, other, child, parent])
        self.assertEqual(response.status_code, 200, self.payload(response))
        for node in (parent, middle, child, other):
            node.refresh_from_db()
            self.assertTrue(node.is_deleted)
        for node in (survivor, other_child, reference):
            node.refresh_from_db()
            self.assertFalse(node.is_deleted)
            self.assertIsNone(node.parent_node_id)
        self.assertEqual(set(TaskItem.objects.filter(is_deleted=True).values_list("pk", flat=True)),
                         {node.task_id for node in (parent, middle, child, other)})
        self.assertFalse(TaskItem.objects.filter(is_task=True, is_deleted=True).exists())
        undo = task_views.undo_last_operation(self.request("post", "/undo", {"token": self.payload(response)["undo"]["token"]}))
        self.assertEqual(undo.status_code, 200, self.payload(undo))
        self.assertEqual({node.pk: (node.parent_node_id, node.sort_order) for node in TaskTreeNode.objects.all()}, before)
        self.assertFalse(TaskTreeNode.objects.filter(is_deleted=True).exists())
        self.assertFalse(TaskItem.objects.filter(is_deleted=True).exists(), "undo restores retired label contents too")

    def test_unauthorized_member_and_stale_version_roll_back_entire_selection(self):
        owned_parent = self.make_node("自己的父任务", owner_id="owner-1")
        allowed = self.make_node("可移除", owner_id="owner-1", parent_node=owned_parent)
        forbidden = self.make_node("无权移除", owner_id="admin-1")
        response = self.remove_selection([allowed, forbidden], user_id="owner-1", system_admin=False)
        self.assertIn(response.status_code, (403, 404), self.payload(response))
        self.assertFalse(TaskTreeNode.objects.filter(is_deleted=True).exists())
        TaskTreeNode.objects.filter(pk=forbidden.pk).update(version=2)
        response = self.remove_selection([allowed, forbidden])
        self.assertEqual(response.status_code, 409, self.payload(response))
        self.assertFalse(TaskTreeNode.objects.filter(is_deleted=True).exists())

    def test_undo_rechecks_permissions_and_rolls_back_restoration(self):
        grant = TaskCompanyTreePermission.objects.create(scope_type="employee", target_id="owner-1", permission_level="manage")
        parent = self.make_node("父任务", owner_id="owner-1")
        first = self.make_node("子一", parent_node=parent)
        second = self.make_node("子二", parent_node=parent)
        for node in (first, second):
            node.display_type = "label"
            node.save(update_fields=["display_type"])
        response = self.remove_selection([first, second], user_id="owner-1", system_admin=False)
        self.assertEqual(response.status_code, 200, self.payload(response))
        grant.delete()
        undo = task_views.undo_last_operation(self.request("post", "/undo", {"token": self.payload(response)["undo"]["token"]},
                                                         user_id="owner-1", system_admin=False))
        self.assertEqual(undo.status_code, 403, self.payload(undo))
        self.assertEqual(TaskTreeNode.objects.filter(is_deleted=True).count(), 2)
