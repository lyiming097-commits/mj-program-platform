import json

from django.test import RequestFactory, TestCase

from . import task_permissions, task_views
from .models import TaskCategory, TaskItem, TaskTreeNode, TaskWorkspace


class MixedTextTreeTests(TestCase):
    """Contract coverage for text nodes embedded below task occurrences."""

    employees = [
        {
            "userId": "admin-1",
            "name": "系统管理员",
            "rawName": "系统管理员",
            "status": "在职",
            "accountStatus": "启用",
            "departments": [],
        },
        {
            "userId": "owner-1",
            "name": "任务负责人",
            "rawName": "任务负责人",
            "status": "在职",
            "accountStatus": "启用",
            "departments": [],
        },
        {
            "userId": "viewer-1",
            "name": "下级任务负责人",
            "rawName": "下级任务负责人",
            "status": "在职",
            "accountStatus": "启用",
            "departments": [],
        },
    ]

    def setUp(self):
        self.factory = RequestFactory()
        self.workspace = TaskWorkspace.objects.create(
            key="default",
            name="混合节点测试空间",
            owner_user_id="admin-1",
            owner_name="系统管理员",
        )

    @staticmethod
    def payload(response) -> dict:
        return json.loads(response.content.decode("utf-8"))

    def request(
        self,
        method: str,
        path: str,
        payload: dict | None = None,
        *,
        user_id: str = "admin-1",
        system_admin: bool = True,
    ):
        normalized_method = method.lower()
        submitted_payload = dict(payload or {})
        if normalized_method != "get":
            self.workspace.refresh_from_db(fields=["revision"])
            submitted_payload.setdefault("revision", str(self.workspace.revision))
            submitted_payload.setdefault("orgRevision", "17")
        body = json.dumps(submitted_payload, ensure_ascii=False)
        if normalized_method == "get":
            request = self.factory.get(path)
        elif normalized_method == "patch":
            request = self.factory.patch(path, data=body, content_type="application/json")
        elif normalized_method == "delete":
            request = self.factory.delete(path, data=body, content_type="application/json")
        else:
            request = self.factory.post(path, data=body, content_type="application/json")
        employee = next(row for row in self.employees if row["userId"] == user_id)
        request.auth_user_id = user_id
        request.auth_user_name = employee["name"]
        request.auth_actor_user_id = user_id
        request.auth_actor_name = employee["name"]
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = system_admin
        request.task_org_snapshot = ([], self.employees, 17)
        return request

    def make_task(self, content: str, *, owner_id: str = "owner-1") -> TaskItem:
        owner = next(row for row in self.employees if row["userId"] == owner_id)
        return TaskItem.objects.create(
            content=content,
            origin_scope=TaskItem.ORIGIN_COMPANY,
            tree_scope=TaskItem.ORIGIN_COMPANY,
            origin_user_id=owner_id,
            origin_user_name=owner["name"],
            created_by_user_id=owner_id,
            created_by_name=owner["name"],
            assignee_user_id=owner_id,
            assignee_user_name=owner["name"],
        )

    def make_node(
        self,
        content: str,
        *,
        owner_id: str = "owner-1",
        parent_node: TaskTreeNode | None = None,
        category: TaskCategory | None = None,
        sort_order: int = 0,
    ) -> TaskTreeNode:
        return TaskTreeNode.objects.create(
            task=self.make_task(content, owner_id=owner_id),
            parent_node=parent_node,
            category=category,
            tree_scope=TaskTreeNode.TREE_COMPANY,
            sort_order=sort_order,
            created_by=owner_id,
            updated_by=owner_id,
        )

    def make_text(
        self,
        name: str,
        *,
        parent: TaskCategory | None = None,
        parent_node: TaskTreeNode | None = None,
        sort_order: int = 0,
    ) -> TaskCategory:
        return TaskCategory.objects.create(
            name=name,
            parent=parent,
            parent_node=parent_node,
            tree_scope=TaskCategory.TREE_COMPANY,
            sort_order=sort_order,
            created_by="owner-1",
            updated_by="owner-1",
        )

    def test_post_creates_and_serializes_text_below_task_node(self):
        parent_node = self.make_node("父任务")

        response = task_views.categories_collection(self.request(
            "post",
            "/api/task-management/categories",
            {
                "name": "任务下的文本",
                "targetType": "task",
                "targetNodeId": str(parent_node.pk),
                "treeScope": "company",
            },
            user_id="owner-1",
            system_admin=True,
        ))

        self.assertEqual(response.status_code, 201, self.payload(response))
        data = self.payload(response)
        category = TaskCategory.objects.get(pk=int(data["item"]["id"]))
        self.assertEqual(category.parent_node_id, parent_node.pk)
        self.assertIsNone(category.parent_id)
        self.assertEqual(data["item"]["parentNodeId"], str(parent_node.pk))
        self.assertEqual(data["item"]["parentId"], "")
        self.assertTrue(data["item"]["hasParent"])
        self.assertFalse(data["item"]["parentHidden"])
        self.assertTrue(data["item"]["canManage"])

    def test_workspace_projects_complete_task_text_task_path(self):
        context_parent = self.make_node("仅作路径的父任务", owner_id="owner-1")
        text = self.make_text("路径中的文本", parent_node=context_parent)
        direct_child = self.make_node(
            "当前用户负责的下级任务",
            owner_id="viewer-1",
            category=text,
        )

        response = task_views.workspace(self.request(
            "get",
            "/api/task-management/workspace?view=company",
            user_id="viewer-1",
            system_admin=False,
        ))

        self.assertEqual(response.status_code, 200, self.payload(response))
        data = self.payload(response)
        nodes = {row["id"]: row for row in data["nodes"]}
        categories = {row["id"]: row for row in data["categoryItems"]}
        self.assertEqual(set(nodes), {str(context_parent.pk), str(direct_child.pk)})
        self.assertEqual(nodes[str(context_parent.pk)]["projectionRole"], "context")
        self.assertEqual(nodes[str(direct_child.pk)]["projectionRole"], "direct")
        self.assertEqual(nodes[str(direct_child.pk)]["categoryId"], str(text.pk))
        self.assertEqual(categories[str(text.pk)]["parentNodeId"], str(context_parent.pk))
        self.assertEqual(categories[str(text.pk)]["projectionRole"], "context")

    def test_parent_task_assignee_does_not_manage_descendant_text(self):
        parent_node = self.make_node("带文本分支的任务")
        text = self.make_text("直属文本", parent_node=parent_node)
        nested_text = self.make_text("下级文本", parent=text)
        owner_request = self.request(
            "get",
            "/api/task-management/workspace?view=company",
            user_id="owner-1",
            system_admin=False,
        )
        viewer_request = self.request(
            "get",
            "/api/task-management/workspace?view=company",
            user_id="viewer-1",
            system_admin=False,
        )

        self.assertFalse(task_permissions.can_manage_category(
            owner_request,
            nested_text,
            self.workspace,
        ))
        self.assertFalse(task_permissions.can_manage_category(
            viewer_request,
            nested_text,
            self.workspace,
        ))

        response = task_views.category_item(
            self.request(
                "patch",
                f"/api/task-management/categories/{nested_text.pk}",
                {"name": "任务管理员已修改"},
                user_id="owner-1",
                system_admin=False,
            ),
            nested_text.pk,
        )
        self.assertEqual(response.status_code, 403, self.payload(response))
        nested_text.refresh_from_db()
        self.assertEqual(nested_text.name, "下级文本")

    def test_text_can_move_and_copy_below_task_nodes(self):
        source_parent = self.make_node("来源父任务")
        destination_parent = self.make_node("目标父任务", sort_order=1)
        moving_text = self.make_text("待移动文本", parent_node=source_parent)
        copied_source = self.make_text(
            "待复制文本",
            parent_node=source_parent,
            sort_order=1,
        )

        move_response = task_views.category_item(
            self.request(
                "patch",
                f"/api/task-management/categories/{moving_text.pk}",
                {
                    "targetType": "task",
                    "targetNodeId": str(destination_parent.pk),
                    "treeScope": "company",
                },
                user_id="owner-1",
                system_admin=True,
            ),
            moving_text.pk,
        )
        self.assertEqual(move_response.status_code, 200, self.payload(move_response))
        moving_text.refresh_from_db()
        self.assertEqual(moving_text.parent_node_id, destination_parent.pk)
        self.assertIsNone(moving_text.parent_id)

        copy_response = task_views.category_copy(
            self.request(
                "post",
                f"/api/task-management/categories/{copied_source.pk}/copy",
                {
                    "sourceTreeKey": "company",
                    "copyMode": "current",
                    "targetType": "task",
                    "targetNodeId": str(destination_parent.pk),
                    "treeScope": "company",
                },
                user_id="owner-1",
                system_admin=True,
            ),
            copied_source.pk,
        )
        self.assertEqual(copy_response.status_code, 201, self.payload(copy_response))
        copied = TaskCategory.objects.get(
            pk=int(self.payload(copy_response)["item"]["id"])
        )
        self.assertEqual(copied.parent_node_id, destination_parent.pk)
        self.assertIsNone(copied.parent_id)
        copied_source.refresh_from_db()
        self.assertEqual(copied_source.parent_node_id, source_parent.pk)

    def test_task_subtree_copy_includes_text_branch(self):
        source_root = self.make_node("复制来源任务")
        source_text = self.make_text("来源任务下文本", parent_node=source_root)
        source_child = self.make_node("文本下的任务", category=source_text)

        response = task_views.task_nodes_collection(self.request(
            "post",
            "/api/task-management/task-nodes",
            {
                "taskId": str(source_root.task_id),
                "sourceNodeId": str(source_root.pk),
                "sourceNodeVersion": str(source_root.version),
                "sourceTreeKey": "company",
                "includeDescendants": True,
                "treeScope": "company",
            },
        ))

        self.assertEqual(response.status_code, 201, self.payload(response))
        data = self.payload(response)
        self.assertEqual(len(data["createdCategoryIds"]), 1)
        self.assertEqual(len(data["createdNodeIds"]), 2)
        copied_root = TaskTreeNode.objects.get(pk=int(data["node"]["id"]))
        copied_text = TaskCategory.objects.get(
            pk=int(data["createdCategoryIds"][0])
        )
        copied_child = TaskTreeNode.objects.get(
            pk=int(next(
                node_id
                for node_id in data["createdNodeIds"]
                if int(node_id) != copied_root.pk
            ))
        )
        self.assertEqual(copied_root.task_id, source_root.task_id)
        self.assertEqual(copied_text.parent_node_id, copied_root.pk)
        self.assertEqual(copied_text.name, source_text.name)
        self.assertEqual(copied_child.task_id, source_child.task_id)
        self.assertEqual(copied_child.category_id, copied_text.pk)
        self.assertIsNone(copied_child.parent_node_id)

    def test_removing_task_promotes_direct_text_child(self):
        original = self.make_node("待移除任务")
        removed = TaskTreeNode.objects.create(task=original.task, tree_scope="company")
        text_child = self.make_text("应提升的文本", parent_node=removed)
        nested_task = self.make_node("文本下任务", category=text_child)

        response = task_views.task_node_item(
            self.request(
                "delete",
                f"/api/task-management/task-nodes/{removed.pk}",
                {"nodeVersion": str(removed.version)},
            ),
            removed.pk,
        )

        self.assertEqual(response.status_code, 200, self.payload(response))
        removed.refresh_from_db()
        text_child.refresh_from_db()
        nested_task.refresh_from_db()
        self.assertTrue(removed.is_deleted)
        self.assertIsNone(text_child.parent_node_id)
        self.assertIsNone(text_child.parent_id)
        self.assertTrue(text_child.is_active)
        self.assertEqual(nested_task.category_id, text_child.pk)

    def test_undo_task_remove_restores_direct_text_child(self):
        original_parent = self.make_node("移除前的上级任务")
        original = self.make_node("可撤销的任务")
        removed = TaskTreeNode.objects.create(task=original.task, tree_scope="company", parent_node=original_parent)
        text_child = self.make_text("随任务提升的文本", parent_node=removed)

        remove_response = task_views.task_node_item(
            self.request(
                "delete",
                f"/api/task-management/task-nodes/{removed.pk}",
                {"nodeVersion": str(removed.version)},
            ),
            removed.pk,
        )
        self.assertEqual(remove_response.status_code, 200, self.payload(remove_response))
        remove_data = self.payload(remove_response)
        text_child.refresh_from_db()
        self.assertEqual(text_child.parent_node_id, original_parent.pk)

        undo_response = task_views.undo_last_operation(self.request(
            "post",
            "/api/task-management/undo",
            {
                "token": remove_data["undo"]["token"],
                "revision": remove_data["revision"],
            },
        ))

        self.assertEqual(undo_response.status_code, 200, self.payload(undo_response))
        removed.refresh_from_db()
        text_child.refresh_from_db()
        self.assertFalse(removed.is_deleted)
        self.assertEqual(removed.parent_node_id, original_parent.pk)
        self.assertEqual(text_child.parent_node_id, removed.pk)

    def test_text_below_task_converts_to_task_and_keeps_mixed_children(self):
        parent_node = self.make_node("转换位置的上级任务")
        text = self.make_text("任务下待转换文本", parent_node=parent_node)
        child_text = self.make_text("转换后保留的子文本", parent=text)
        child_task = self.make_node("转换后保留的子任务", category=text, sort_order=1)

        response = task_views.category_convert_to_task(
            self.request(
                "post",
                f"/api/task-management/categories/{text.pk}/convert-to-task",
            ),
            text.pk,
        )

        self.assertEqual(response.status_code, 201, self.payload(response))
        converted_node = TaskTreeNode.objects.get(
            pk=int(self.payload(response)["node"]["id"])
        )
        text.refresh_from_db()
        child_text.refresh_from_db()
        child_task.refresh_from_db()
        self.assertFalse(text.is_active)
        self.assertEqual(converted_node.parent_node_id, parent_node.pk)
        self.assertEqual(converted_node.category_id, parent_node.category_id)
        self.assertEqual(child_text.parent_node_id, converted_node.pk)
        self.assertIsNone(child_text.parent_id)
        self.assertEqual(child_task.parent_node_id, converted_node.pk)
        self.assertEqual(child_task.category_id, parent_node.category_id)

    def test_undo_text_move_restores_parent_task_node(self):
        original_parent = self.make_node("原父任务")
        destination_parent = self.make_node("新父任务", sort_order=1)
        text = self.make_text("需要撤销移动的文本", parent_node=original_parent)

        move_response = task_views.category_item(
            self.request(
                "patch",
                f"/api/task-management/categories/{text.pk}",
                {
                    "targetType": "task",
                    "targetNodeId": str(destination_parent.pk),
                    "treeScope": "company",
                },
            ),
            text.pk,
        )
        self.assertEqual(move_response.status_code, 200, self.payload(move_response))
        move_data = self.payload(move_response)
        self.assertIn("undo", move_data)
        text.refresh_from_db()
        self.assertEqual(text.parent_node_id, destination_parent.pk)

        undo_response = task_views.undo_last_operation(self.request(
            "post",
            "/api/task-management/undo",
            {
                "token": move_data["undo"]["token"],
                "revision": move_data["revision"],
            },
        ))

        self.assertEqual(undo_response.status_code, 200, self.payload(undo_response))
        text.refresh_from_db()
        self.assertEqual(text.parent_node_id, original_parent.pk)
        self.assertIsNone(text.parent_id)
