import importlib
from datetime import date
from types import SimpleNamespace

from django.apps import apps
from django.db import connection

from . import task_permissions, task_views
from .department_directory import sync_auth_departments
from .models import TaskAssignee, TaskDepartment, TaskItem, TaskProcessRecord, TaskTreeNode, TaskUserView, TaskUserViewPermission
from .test_mixed_text_tree import MixedTextTreeTests


class UnifiedNodeTests(MixedTextTreeTests):
    def label(self, title="标签", *, parent=None, scope="company", owner="", view=None):
        item = task_views._new_label_content(title, (scope, None, owner, getattr(view, "pk", None)), "admin-1")
        return TaskTreeNode.objects.create(
            task=item, display_type="label", parent_node=parent, tree_scope=scope,
            tree_user_id=owner, tree_view=view,
        )

    def convert(self, node, display, **identity):
        return task_views.task_node_presentation(self.request(
            "patch", f"/task-nodes/{node.pk}/presentation",
            {"displayType": display, "nodeVersion": node.version}, **identity,
        ), node.pk)

    def copy(self, node, *, parent=None, descendants=False):
        return task_views.task_nodes_collection(self.request("post", "/task-nodes", {
            "taskId": str(node.task_id), "sourceNodeId": str(node.pk),
            "sourceNodeVersion": node.version, "sourceTreeKey": "company",
            "includeDescendants": descendants, "treeScope": "company",
            "parentNodeId": str(parent.pk) if parent else None,
        }))

    def test_create_label_has_no_task_workflow_or_old_category(self):
        parent = self.make_node("可管理的父任务")
        response = task_views.tasks_collection(self.request("post", "/tasks", {
            "displayType": "label", "content": "新的标签", "originScope": "person",
            "parentNodeId": str(parent.pk), "treeScope": "company",
        }, user_id="owner-1", system_admin=True))
        self.assertEqual(response.status_code, 201, self.payload(response))
        node = TaskTreeNode.objects.get(pk=self.payload(response)["node"]["id"])
        self.assertFalse(node.task.is_task)
        self.assertEqual(node.display_type, "label")
        self.assertEqual(node.parent_node_id, parent.pk)
        self.assertIsNone(node.category_id)
        self.assertIsNone(node.task.start_date)
        self.assertIsNone(node.task.estimated_completion_date)
        self.assertEqual(node.task.workflow_stage, "")
        self.assertFalse(node.task.assignees.exists())
        self.assertFalse(node.task.process_records.exists())
        self.assertEqual(self.payload(response)["task"]["availableProcessActions"], [])

    def test_round_trip_keeps_positions_but_never_restores_old_references(self):
        node = self.make_node("共享标题", owner_id="admin-1")
        child = self.label("下级", parent=node)
        other = TaskTreeNode.objects.create(task=node.task, tree_scope="company")
        task = node.task
        task.detail_html = "<p>保留详情</p>"
        task.detail_text = "保留详情"
        task.estimated_completion_date = date(2026, 10, 20)
        task.workflow_stage = TaskItem.WORKFLOW_STAGE_COMPLETED
        task.save()
        before = (task.version, task.start_date, task.estimated_completion_date, task.detail_html)
        for presentation in ("label", "task"):
            response = self.convert(node, presentation)
            self.assertEqual(response.status_code, 200, self.payload(response))
            node.refresh_from_db()
            other.refresh_from_db()
            task.refresh_from_db()
            child.refresh_from_db()
            self.assertEqual(node.display_type, presentation)
            self.assertEqual(other.display_type, "label")
            self.assertEqual(child.parent_node_id, node.pk)
            self.assertNotEqual(node.task_id, other.task_id)
            self.assertNotEqual(node.task_id, task.pk)
            self.assertTrue(task.is_deleted)
            self.assertEqual(task.workflow_stage, TaskItem.WORKFLOW_STAGE_COMPLETED)
            self.assertEqual((task.start_date, task.estimated_completion_date, task.detail_html), before[1:])
        self.assertEqual(node.task.workflow_stage, "processing")

    def test_same_named_labels_can_be_created_as_siblings_and_descendants(self):
        nodes = []
        for parent_id in [None, None, "first", "first"]:
            response = task_views.tasks_collection(self.request("post", "/tasks", {
                "displayType": "label", "content": "231", "originScope": "person",
                "treeScope": "person", "treeUserId": "admin-1",
                "parentNodeId": nodes[0].pk if parent_id else None,
            }))
            self.assertEqual(response.status_code, 201, self.payload(response))
            nodes.append(TaskTreeNode.objects.get(pk=self.payload(response)["node"]["id"]))
        self.assertEqual(len({node.task_id for node in nodes}), 4)
        self.assertEqual([node.parent_node_id for node in nodes], [None, None, nodes[0].pk, nodes[0].pk])


    def test_node_task_creation_leaves_estimated_date_empty_unless_supplied(self):
        for fields, expected in (
            ({}, None),
            ({"estimatedCompletionDate": None}, None),
            ({"estimatedCompletionDate": ""}, None),
            ({"estimatedCompletionDate": "2026-11-20"}, date(2026, 11, 20)),
        ):
            with self.subTest(fields=fields):
                response = task_views.tasks_collection(self.request("post", "/tasks", {
                    "content": "未排截止日期的任务", "originScope": "person",
                    "parentNodeId": None, "treeScope": "person", "treeUserId": "admin-1",
                    "recipients": [{"type": "employee", "id": "admin-1"}],
                    "startDate": "2026-11-10", **fields,
                }))
                self.assertEqual(response.status_code, 201, self.payload(response))
                node = TaskTreeNode.objects.get(pk=self.payload(response)["node"]["id"])
                self.assertEqual(node.task.start_date, date(2026, 11, 10))
                self.assertEqual(node.task.estimated_completion_date, expected)
                self.assertEqual(
                    self.payload(response)["item"]["estimatedCompletionDate"],
                    expected.isoformat() if expected else "",
                )

    def test_promotion_after_detachment_does_not_rename_or_restore_former_references(self):
        node = self.label()
        response = self.convert(node, "task")
        self.assertEqual(response.status_code, 200, self.payload(response))
        node.refresh_from_db()
        task = TaskItem.objects.get(pk=node.task_id)
        self.assertTrue(task.is_task)
        self.assertEqual(task.assignee_user_id, "")
        self.assertEqual(task.workflow_stage, "processing")
        self.assertEqual(task.start_date, task_views.timezone.localdate())
        self.assertIsNone(task.estimated_completion_date)
        self.assertFalse(task.completion_confirmation_required)
        self.assertEqual(TaskAssignee.objects.filter(task=task).count(), 0)
        self.assertEqual(TaskProcessRecord.objects.filter(task=task).count(), 1)
        copied = self.copy(node)
        self.assertEqual(copied.status_code, 201, self.payload(copied))
        other_id = self.payload(copied)["node"]["id"]
        self.assertEqual(self.convert(node, "label").status_code, 200)
        node.refresh_from_db()
        label = node.task
        renamed = task_views.task_item(self.request("patch", f"/tasks/{label.pk}", {
            "content": "独立新标题", "version": label.version,
        }), label.pk)
        self.assertEqual(renamed.status_code, 200, self.payload(renamed))
        self.assertNotEqual(TaskTreeNode.objects.get(pk=other_id).task.content, "独立新标题")
        self.assertEqual(self.convert(node, "task").status_code, 200)
        self.assertEqual(TaskProcessRecord.objects.filter(task=task, action="created").count(), 1)

    def test_label_copy_detaches_content_and_subtree_tasks_remain_linked(self):
        label = self.label("独立标签")
        nested_label = self.label("下级标签", parent=label)
        child = self.make_node("关联子任务", parent_node=nested_label)
        for include_descendants in (False, True):
            response = self.copy(label, descendants=include_descendants)
            self.assertEqual(response.status_code, 201, self.payload(response))
            copied = TaskTreeNode.objects.get(pk=self.payload(response)["node"]["id"])
            self.assertNotEqual(copied.task_id, label.task_id)
            self.assertEqual(copied.display_type, "label")
            self.assertFalse(copied.task.is_task)
            children = list(copied.child_nodes.all())
            self.assertEqual(len(children), int(include_descendants))
            if include_descendants:
                self.assertNotEqual(children[0].task_id, nested_label.task_id)
                self.assertEqual(children[0].child_nodes.get().task_id, child.task_id)

    def test_task_presented_as_label_is_copied_as_independent_plain_title(self):
        node = self.make_node("曾经的任务", owner_id="admin-1")
        self.assertEqual(self.convert(node, "label").status_code, 200)
        node.refresh_from_db()
        response = self.copy(node)
        self.assertEqual(response.status_code, 201, self.payload(response))
        copied = TaskTreeNode.objects.get(pk=self.payload(response)["node"]["id"])
        self.assertNotEqual(copied.task_id, node.task_id)
        self.assertFalse(copied.task.is_task)
        self.assertEqual(copied.task.content, node.task.content)

    def test_unified_label_move_remove_and_undo_preserve_children_and_task_references(self):
        label = self.label("移动的标签")
        child = self.make_node("关联任务", parent_node=label)
        other = TaskTreeNode.objects.create(task=child.task, tree_scope="company")
        target = self.label("目标标签")
        response = task_views.task_node_move(self.request("post", "/move", {
            "parentNodeId": str(target.pk), "nodeVersion": label.version,
        }), label.pk)
        self.assertEqual(response.status_code, 200, self.payload(response))
        label.refresh_from_db()
        child.refresh_from_db()
        self.assertEqual(label.parent_node_id, target.pk)
        self.assertEqual(child.parent_node_id, label.pk)
        removed = task_views.task_node_item(self.request("delete", "/task-nodes", {
            "nodeVersion": label.version,
        }), label.pk)
        self.assertEqual(removed.status_code, 200, self.payload(removed))
        child.refresh_from_db()
        self.assertEqual(child.parent_node_id, target.pk)
        undone = task_views.undo_last_operation(self.request("post", "/undo", {
            "token": self.payload(removed)["undo"]["token"],
        }))
        self.assertEqual(undone.status_code, 200, self.payload(undone))
        label.refresh_from_db()
        child.refresh_from_db()
        other.refresh_from_db()
        self.assertFalse(label.is_deleted)
        self.assertEqual(label.display_type, "label")
        self.assertEqual(label.parent_node_id, target.pk)
        self.assertEqual(child.parent_node_id, label.pk)
        self.assertFalse(other.is_deleted)
        self.assertIsNone(other.parent_node_id)
        self.assertEqual(other.task_id, child.task_id)

    def test_batch_copy_keeps_label_content_independent_and_task_content_shared(self):
        label = self.label("批量标签")
        child = self.make_node("标签下关联任务", parent_node=label)
        task = self.make_node("并列关联任务")
        target = self.label("目标")
        response = task_views.tree_nodes_batch_transfer(self.request("post", "/batch-transfer", {
            "mode": "copy",
            "sources": [{"kind": "task", "id": str(node.pk), "nodeVersion": node.version,
                         "sourceTreeKey": "company"} for node in (label, task)],
            "placement": "inside", "targetType": "task", "targetNodeId": str(target.pk),
            "targetId": str(target.pk), "treeScope": "company",
        }))
        self.assertEqual(response.status_code, 200, self.payload(response))
        copies = [TaskTreeNode.objects.get(pk=root["id"]) for root in self.payload(response)["roots"]]
        self.assertEqual(len(copies), 2)
        self.assertNotEqual(copies[0].task_id, label.task_id)
        self.assertFalse(copies[0].task.is_task)
        self.assertEqual(copies[0].display_type, "label")
        self.assertEqual(copies[0].child_nodes.get().task_id, child.task_id)
        self.assertEqual(copies[1].task_id, task.task_id)
        self.assertTrue(all(node.parent_node_id == target.pk for node in copies))

    def test_plain_label_cannot_be_assigned_to_task_timeline(self):
        label = self.label()
        response = task_views.task_todo_category(self.request("patch", "/todo-category", {
            "categoryId": None,
        }), label.task_id)
        self.assertEqual(response.status_code, 404, self.payload(response))

    def test_plain_label_rename_does_not_initialize_task_fields(self):
        label = self.label()
        response = task_views.task_item(self.request("patch", "/tasks", {
            "content": "重命名后的标签", "version": label.task.version,
        }), label.task_id)
        self.assertEqual(response.status_code, 200, self.payload(response))
        label.task.refresh_from_db()
        self.assertEqual(label.task.content, "重命名后的标签")
        self.assertFalse(label.task.is_task)
        self.assertEqual(label.task.workflow_stage, "")
        self.assertIsNone(label.task.start_date)
        self.assertFalse(label.task.assignees.exists())
        denied = task_views.task_item(self.request("patch", "/tasks", {
            "estimatedCompletionDate": "2026-10-08", "version": label.task.version,
        }), label.task_id)
        self.assertEqual(denied.status_code, 400, self.payload(denied))

    def test_department_labels_are_manageable_by_default_members_and_supervisor(self):
        departments = [{"deptId": 701, "name": "产品部", "managerUserIds": ["admin-1"]}]
        employees = [dict(row, departments=[{"deptId": 701}]) for row in self.employees]
        sync_auth_departments(departments, org_revision=17, employees=employees)
        department = TaskDepartment.objects.get(auth_department_id=701)
        label = self.label()
        label.tree_scope = "department"
        label.tree_department = department
        label.save(update_fields=["tree_scope", "tree_department"])
        for user_id, level in (("owner-1", "manage"), ("admin-1", "manage")):
            request = self.request("get", "/workspace", user_id=user_id, system_admin=False)
            request.task_org_snapshot = (departments, employees, 17)
            self.assertEqual(task_permissions.plain_node_permission_level(request, label, self.workspace), level)
            self.assertEqual(task_permissions.can_edit_task(request, label.task, self.workspace), level == "manage")
            self.assertEqual(task_permissions.can_move_task_node(request, label, self.workspace), level == "manage")

    def test_conversion_requires_content_and_structure_permission_and_current_version(self):
        node = self.make_node("无法移动的公司任务", owner_id="owner-1")
        denied = self.convert(node, "label", user_id="owner-1", system_admin=False)
        self.assertEqual(denied.status_code, 403, self.payload(denied))
        self.assertEqual(self.convert(node, "label").status_code, 403, "管理员不能通过转标签删除他人本体")
        self.assertEqual(self.convert(node, "label", user_id="owner-1", system_admin=True).status_code, 200)
        stale = self.convert(node, "task")
        self.assertEqual(stale.status_code, 409, self.payload(stale))
        node.refresh_from_db()
        self.assertEqual(node.display_type, "label")

    def test_shared_view_grants_plain_label_access_without_granting_task_content(self):
        view = TaskUserView.objects.create(owner_user_id="owner-1", key="", name="共享视图")
        TaskUserViewPermission.objects.create(
            view=view, scope_type="employee", target_id="viewer-1", target_name="查看者", permission_level="manage",
        )
        label = self.label(scope="person", owner="owner-1", view=view)
        task = self.make_task("不能因转换获得权限", owner_id="owner-1")
        # This is an external reference, not a task created in the shared view.
        TaskTreeNode.objects.create(task=task, tree_scope="company")
        task_node = TaskTreeNode.objects.create(task=task, display_type="label", tree_scope="person", tree_user_id="owner-1", tree_view=view)
        request = self.request("get", "/workspace", user_id="viewer-1", system_admin=False)
        self.assertTrue(task_permissions.can_edit_task(request, label.task, self.workspace))
        self.assertFalse(task_permissions.can_edit_task(request, task, self.workspace))
        denied = self.convert(task_node, "task", user_id="viewer-1", system_admin=False)
        self.assertEqual(denied.status_code, 403, self.payload(denied))

    def test_migration_preserves_mixed_parent_paths_and_sort_order(self):
        root = self.make_text("旧根标签", sort_order=0)
        parent = self.make_node("父任务", category=root)
        child_label = self.make_text("任务下标签", parent_node=parent, sort_order=0)
        sibling_task = self.make_node("同级任务", parent_node=parent, category=root, sort_order=0)
        leaf = self.make_node("叶子任务", category=child_label)
        migration = importlib.import_module("task_management_api.migrations.0038_migrate_labels_to_tree_nodes")
        migration.migrate_labels(apps, SimpleNamespace(connection=connection))
        migrated_root = TaskTreeNode.objects.get(legacy_category_id=root.pk)
        migrated_child = TaskTreeNode.objects.get(legacy_category_id=child_label.pk)
        for row in (parent, sibling_task, leaf, root):
            row.refresh_from_db()
        self.assertEqual(parent.parent_node_id, migrated_root.pk)
        self.assertEqual(migrated_child.parent_node_id, parent.pk)
        self.assertEqual(leaf.parent_node_id, migrated_child.pk)
        self.assertLess(migrated_child.sort_order, sibling_task.sort_order)
        self.assertIsNone(leaf.category_id)
        self.assertFalse(root.is_active)
        self.assertFalse(migrated_root.task.is_task)
