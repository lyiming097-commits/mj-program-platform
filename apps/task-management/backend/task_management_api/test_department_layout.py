from django.test import TestCase

from . import task_views, tests as helpers
from .models import TaskDepartment, TaskDepartmentTreePermission, TaskDepartmentTreePreference, TaskItem, TaskTreeNode


class DepartmentLayoutTests(TestCase):
    def setUp(self):
        self.fixture = helpers.TaskDomainTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.first = self.fixture.department
        self.second = self.fixture.make_auth_department("第二部门", member_ids=["member-1"])
        task_views._org_snapshot(self.request(), required=True)
        self.anchor = self.label(self.first)

    def request(self, user="member-1", method="get", payload=None, **kwargs):
        return self.fixture.request(method, "/api/task-management/workspace?view=department", payload, user_id=user, **kwargs)

    def label(self, department, **kwargs):
        task = TaskItem.objects.create(content="摆放标签", is_task=False, workflow_stage="", start_date=None, origin_user_id="manager-1")
        return TaskTreeNode.objects.create(task=task, display_type="label", tree_scope="department", tree_department=department, **kwargs)

    def move(self, source=None, anchor=None, user="member-1", version=1, **extra):
        return task_views.department_tree_layout(self.request(user, "patch", {
            "parentNodeId": (anchor or self.anchor).pk,
            "layoutVersion": version, **extra,
        }), (source or self.second).pk)

    def roots(self, user):
        response = task_views.workspace(self.request(user))
        self.assertEqual(response.status_code, 200, response.content)
        return {row["id"]: row for row in self.fixture.payload(response)["departmentRoots"]}

    def test_department_nesting_is_rejected_without_changing_business_data(self):
        before = {
            "nodes": list(TaskTreeNode.objects.values()),
            "tasks": list(TaskItem.objects.values()),
            "departments": list(TaskDepartment.objects.values()),
            "permissions": list(TaskDepartmentTreePermission.objects.values()),
        }
        for target in (
            {"parentNodeId": self.anchor.pk},
            {"parentNodeId": None, "parentDepartmentId": self.first.pk},
            {"parentNodeId": None, "parentDepartmentId": self.second.pk},
            {"parentNodeId": None, "parentCategoryId": 123},
            {"parentNodeId": None, "layoutIndex": 0},
            {"parentNodeId": None, "siblingPositions": [
                {"id": self.first.pk, "layoutIndex": 0, "layoutVersion": 1},
            ]},
        ):
            with self.subTest(target=target):
                response = self.move(**target)
                self.assertEqual(response.status_code, 400, response.content)
                self.assertEqual(self.fixture.payload(response)["code"], "DEPARTMENT_ROOT_ONLY")
        self.assertFalse(TaskDepartmentTreePreference.objects.exists())
        self.assertEqual(list(TaskTreeNode.objects.values()), before["nodes"])
        self.assertEqual(list(TaskItem.objects.values()), before["tasks"])
        self.assertEqual(list(TaskDepartment.objects.values()), before["departments"])
        self.assertEqual(list(TaskDepartmentTreePermission.objects.values()), before["permissions"])

    def test_legacy_reset_is_personal_versioned_and_preserves_visibility_and_tasks(self):
        saved = TaskDepartmentTreePreference.objects.create(
            department=self.second, user_id="member-1", sort_order=7, is_hidden=True,
            layout_parent_node=self.anchor, layout_index=2, layout_version=3,
        )
        before_nodes = list(TaskTreeNode.objects.values())
        before_tasks = list(TaskItem.objects.values())
        root = self.roots("member-1")[str(self.second.pk)]
        self.assertEqual(root["layoutParentNodeId"], "")
        self.assertEqual(root["layoutParentDepartmentId"], "")
        self.assertIsNone(root["layoutIndex"])
        conflict = self.move(parentNodeId=None, version=2)
        self.assertEqual(conflict.status_code, 409, conflict.content)
        denied = self.move(user="manager-1", parentNodeId=None, version=3)
        self.assertEqual(denied.status_code, 403, denied.content)
        saved.refresh_from_db()
        self.assertEqual(saved.layout_parent_node_id, self.anchor.pk)
        response = self.move(parentNodeId=None, version=3, userId="manager-1")
        self.assertEqual(response.status_code, 200, response.content)
        saved.refresh_from_db()
        self.assertIsNone(saved.layout_parent_node_id)
        self.assertIsNone(saved.layout_parent_category_id)
        self.assertIsNone(saved.layout_parent_department_id)
        self.assertIsNone(saved.layout_index)
        self.assertEqual((saved.layout_version, saved.sort_order, saved.is_hidden), (4, 7, True))
        self.assertFalse(TaskDepartmentTreePreference.objects.filter(user_id="manager-1").exists())
        self.assertEqual(list(TaskTreeNode.objects.values()), before_nodes)
        self.assertEqual(list(TaskItem.objects.values()), before_tasks)

    def test_deleted_legacy_anchor_does_not_block_reset(self):
        TaskDepartmentTreePreference.objects.create(
            department=self.second, user_id="member-1", layout_parent_node=self.anchor,
        )
        TaskTreeNode.objects.filter(pk=self.anchor.pk).update(is_deleted=True)
        response = self.move(parentNodeId=None)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.fixture.payload(response)["layoutParentNodeId"], "")

    def test_legacy_department_parent_can_only_be_cleared(self):
        saved = TaskDepartmentTreePreference.objects.create(
            department=self.second, user_id="member-1", layout_parent_department=self.first,
        )
        response = self.move(parentNodeId=None)
        self.assertEqual(response.status_code, 200, response.content)
        saved.refresh_from_db()
        self.assertIsNone(saved.layout_parent_department_id)

    def test_flat_root_order_and_hidden_preferences_are_independent_per_user(self):
        TaskDepartmentTreePreference.objects.create(
            department=self.second, user_id="admin-1", sort_order=7, is_hidden=True,
        )
        response = task_views.department_tree_preferences(self.request(method="patch", payload={"items": [
            {"id": str(self.second.pk), "hidden": False},
            {"id": str(self.first.pk), "hidden": True},
        ]}))
        self.assertEqual(response.status_code, 200, response.content)
        first = TaskDepartmentTreePreference.objects.get(user_id="member-1", department=self.first)
        second = TaskDepartmentTreePreference.objects.get(user_id="member-1", department=self.second)
        self.assertEqual((first.sort_order, first.is_hidden), (1, True))
        self.assertEqual((second.sort_order, second.is_hidden), (0, False))
        self.assertIsNone(first.layout_parent_department_id)
        self.assertIsNone(second.layout_parent_department_id)
        other = TaskDepartmentTreePreference.objects.get(user_id="admin-1", department=self.second)
        self.assertEqual((other.sort_order, other.is_hidden), (7, True))

    def test_invalid_or_unauthorized_root_order_changes_are_atomic(self):
        outside = self.fixture.make_auth_department("不可查看", member_ids=["other-1"])
        response = task_views.department_tree_preferences(self.request(method="patch", payload={"items": [
            {"id": str(self.second.pk), "hidden": False},
            {"id": str(outside.pk), "hidden": False},
        ]}))
        self.assertEqual(response.status_code, 403, response.content)
        for index in (-1, True, "2", 0.5, 2147483648):
            self.assertEqual(self.move(parentNodeId=None, layoutIndex=index).status_code, 400)
        self.assertFalse(TaskDepartmentTreePreference.objects.exists())

    def transfer(self, source, user="admin-1", **extra):
        return task_views.tree_nodes_batch_transfer(self.request(user, "post", {
            "mode": "move", "sources": [{"kind": "task", "id": str(source.pk),
                "sourceTreeKey": f"department:{source.tree_department_id}", "nodeVersion": source.version}],
            "treeScope": "department", "treeDepartmentId": str(self.first.pk),
            "placement": "inside", **extra,
        }))

    def test_single_node_can_move_into_department_and_append_within_current_parent(self):
        sibling = self.label(self.first, sort_order=1)
        child = self.label(self.first, parent_node=self.anchor)
        response = self.transfer(child, user="manager-1")
        self.assertEqual(response.status_code, 200, response.content)
        child.refresh_from_db()
        self.assertIsNone(child.parent_node_id)
        self.assertGreater(child.sort_order, sibling.sort_order)
        response = self.transfer(self.anchor, user="manager-1")
        self.assertEqual(response.status_code, 200, response.content)
        self.anchor.refresh_from_db()
        child.refresh_from_db()
        self.assertGreater(self.anchor.sort_order, child.sort_order)

    def test_single_node_move_and_personal_department_order_are_undone_together(self):
        child = self.label(self.first, parent_node=self.anchor)
        before_nodes = list(TaskTreeNode.objects.values("id", "parent_node_id", "sort_order"))
        response = self.transfer(child, departmentPositions=[{
            "id": self.second.pk, "layoutIndex": 2, "layoutVersion": 1,
        }])
        self.assertEqual(response.status_code, 200, response.content)
        data = self.fixture.payload(response)
        self.assertEqual(data["sourceCount"], 1)
        peer = TaskDepartmentTreePreference.objects.get(department=self.second, user_id="admin-1")
        self.assertEqual((peer.layout_index, peer.layout_version), (2, 2))
        self.assertFalse(TaskDepartmentTreePreference.objects.filter(user_id="member-1").exists())
        response = task_views.undo_last_operation(self.request("admin-1", "post", {
            "token": data["undo"]["token"], "revision": data["revision"],
        }))
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(list(TaskTreeNode.objects.values("id", "parent_node_id", "sort_order")), before_nodes)
        peer.refresh_from_db()
        self.assertIsNone(peer.layout_index)
        self.assertEqual(peer.layout_version, 3)

    def test_stale_department_order_rolls_back_node_move_and_all_other_positions(self):
        child = self.label(self.first, parent_node=self.anchor)
        before_nodes = list(TaskTreeNode.objects.values())
        response = self.transfer(child, departmentPositions=[
            {"id": self.first.pk, "layoutIndex": 0, "layoutVersion": 1},
            {"id": self.second.pk, "layoutIndex": 1, "layoutVersion": 0},
        ])
        self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual(self.fixture.payload(response)["code"], "DEPARTMENT_LAYOUT_CONFLICT")
        self.assertEqual(list(TaskTreeNode.objects.values()), before_nodes)
        self.assertFalse(TaskDepartmentTreePreference.objects.exists())

    def test_node_write_and_layout_write_keep_separate_authorization(self):
        TaskDepartmentTreePermission.objects.create(department=self.first, scope_type="excludedMember",
            target_id="member-1", permission_level="manage")
        child = self.label(self.first, parent_node=self.anchor)
        before_nodes = list(TaskTreeNode.objects.values())
        response = self.transfer(child, user="member-1")
        self.assertEqual(response.status_code, 403, response.content)
        response = self.transfer(child, user="manager-1", departmentPositions=[{
            "id": self.second.pk, "layoutIndex": 0, "layoutVersion": 1,
        }])
        self.assertEqual(response.status_code, 403, response.content)
        self.assertEqual(list(TaskTreeNode.objects.values()), before_nodes)
        self.assertFalse(TaskDepartmentTreePreference.objects.exists())

    def test_changed_personal_layout_prevents_partial_node_undo(self):
        child = self.label(self.first, parent_node=self.anchor)
        response = self.transfer(child, departmentPositions=[{
            "id": self.second.pk, "layoutIndex": 1, "layoutVersion": 1,
        }])
        self.assertEqual(response.status_code, 200, response.content)
        data = self.fixture.payload(response)
        before_nodes = list(TaskTreeNode.objects.values())
        TaskDepartmentTreePreference.objects.filter(user_id="admin-1", department=self.second).update(layout_version=3)
        response = task_views.undo_last_operation(self.request("admin-1", "post", {
            "token": data["undo"]["token"], "revision": data["revision"],
        }))
        self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual(list(TaskTreeNode.objects.values()), before_nodes)
