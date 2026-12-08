from datetime import date, timedelta
from types import SimpleNamespace
import importlib

from django.apps import apps
from django.db import connection
from django.test import TestCase

from . import task_permissions as p, task_views as api, todo_timeline
from .models import TaskItem, TaskTreeNode, TaskUserView, TaskUserViewPermission, TaskHistoryLog, TaskTodoCategory, TaskTodoTimelineVersion
from .test_mixed_text_tree import MixedTextTreeTests as Fixtures
from .task_identity import bind_todo_original, is_original_todo_position, delete_todo_positions, restore_todo_positions


class CreationAuthorityTests(TestCase):
    def setUp(self):
        self.fixture = Fixtures()
        self.fixture.setUp()
        self.view = TaskUserView.objects.create(owner_user_id="owner-1", name="来源")
        self.target = TaskUserView.objects.create(owner_user_id="viewer-1", name="引用视图")

    def request(self, user="owner-1", method="get", payload=None, admin=False):
        return self.fixture.request(method, "/tasks", payload, user_id=user, system_admin=admin)

    def node(self, name="任务", view=None, parent=None, **fields):
        task = TaskItem.objects.create(content=name, origin_scope="person", origin_user_id="admin-1", created_by_user_id="owner-1", **fields)
        view = view or self.view
        return TaskTreeNode.objects.create(task=task, tree_scope="person", tree_user_id=view.owner_user_id,
            tree_view=view, parent_node=parent)

    def test_source_acl_is_live_and_does_not_follow_moving_original(self):
        node = self.node()
        task = node.task
        self.assertTrue(p.can_delete_task(self.request(), task))
        self.assertFalse(p.can_edit_task(self.request("admin-1"), task), "initiator alone is no longer authority")
        grant = TaskUserViewPermission.objects.create(view=self.view, scope_type="employee",
            target_id="viewer-1", permission_level="manage")
        self.assertTrue(p.can_edit_task(self.request("viewer-1"), task))
        node.tree_view = self.target
        node.tree_user_id = "viewer-1"
        node.save()
        task.refresh_from_db()
        self.assertEqual(task.source_view_id, self.view.pk)
        self.assertEqual(task.original_node_id, node.pk)
        grant.delete()
        self.assertFalse(p.can_edit_task(self.request("viewer-1"), task))
        self.assertTrue(p.can_edit_task(self.request(), task))

    def test_assignee_edits_only_self_not_children_or_structure_or_global_delete(self):
        parent = self.node(assignee_user_id="viewer-1")
        child = self.node("下级", parent=parent)
        request = self.request("viewer-1")
        self.assertTrue(p.can_edit_task(request, parent.task))
        self.assertFalse(p.can_delete_task(request, parent.task))
        self.assertFalse(p.can_view_task(request, child.task))
        self.assertFalse(p.can_create_task_node(request, namespace=p.task_node_tree_namespace(parent), parent_node=parent))
        self.assertFalse(p.can_move_task_node(request, parent))
        self.assertFalse(p.can_edit_task(self.request("admin-1", admin=True), child.task))

    def test_archived_source_owner_retains_authority_and_assignee_keeps_only_own_task(self):
        node = self.node(assignee_user_id="viewer-1")
        self.view.is_deleted = True
        self.view.save(update_fields=["is_deleted"])
        self.assertTrue(p.can_edit_task(self.request(), node.task))
        self.assertTrue(p.can_delete_task(self.request(), node.task))
        self.assertFalse(p.can_move_task_node(self.request(), node))
        self.assertTrue(p.can_edit_task(self.request("viewer-1"), node.task))
        self.assertFalse(p.can_delete_task(self.request("viewer-1"), node.task))
        self.assertFalse(p.can_delete_task(self.request("admin-1", admin=True), node.task))

    def test_assignee_transfer_revokes_previous_person_without_changing_source(self):
        node = self.node(assignee_user_id="viewer-1")
        self.assertTrue(p.can_edit_task(self.request("viewer-1"), node.task))
        node.task.assignee_user_id = "admin-1"
        node.task.save(update_fields=["assignee_user_id"])
        self.assertFalse(p.can_edit_task(self.request("viewer-1"), node.task))
        self.assertTrue(p.can_edit_task(self.request("admin-1"), node.task))
        self.assertTrue(p.can_delete_task(self.request(), node.task))

    def test_reference_management_does_not_expand_content_permission(self):
        original = self.node()
        ref = TaskTreeNode.objects.create(task=original.task, tree_scope="person",
            tree_user_id="viewer-1", tree_view=self.target)
        self.assertFalse(p.can_view_task(self.request("viewer-1"), ref.task))
        TaskUserViewPermission.objects.create(view=self.view, scope_type="employee",
            target_id="viewer-1", permission_level="view")
        request = self.request("viewer-1")
        self.assertTrue(p.can_move_task_node(request, ref))
        self.assertFalse(p.can_edit_task(request, ref.task))
        self.assertFalse(p.can_delete_task(request, ref.task))
        data = api._serialize_task_node(ref, request)
        self.assertTrue(data["isReference"])
        self.assertTrue(data["canRemoveNode"])
        self.assertFalse(api._serialize_task_node(original, self.request())["canRemoveNode"])

    def test_remove_original_rejected_reference_promotes_child_and_preserves_content(self):
        original = self.node()
        ref = TaskTreeNode.objects.create(task=original.task, tree_scope="person",
            tree_user_id="owner-1", tree_view=self.view)
        child = self.node("独立下级", parent=ref)
        response = api.task_node_item(self.request(method="delete", payload={"nodeVersion": original.version}), original.pk)
        self.assertEqual(response.status_code, 409, response.content)
        response = api.task_node_item(self.request(method="delete", payload={"nodeVersion": ref.version}), ref.pk)
        self.assertEqual(response.status_code, 200, response.content)
        child.refresh_from_db()
        self.assertIsNone(child.parent_node_id)
        original.task.refresh_from_db()
        self.assertFalse(original.task.is_deleted)

    def test_global_delete_only_from_original_cleans_all_positions_and_preserves_children(self):
        original = self.node()
        ref = TaskTreeNode.objects.create(task=original.task, tree_scope="person", tree_user_id="viewer-1", tree_view=self.target)
        child = self.node("保留", view=self.target, parent=ref)
        denied = api.task_item(self.request(method="delete", payload={"version": 1, "sourceNodeId": ref.pk}), original.task_id)
        self.assertEqual(denied.status_code, 403, denied.content)
        response = api.task_item(self.request(method="delete", payload={"version": 1, "sourceNodeId": original.pk}), original.task_id)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertFalse(TaskTreeNode.objects.filter(task=original.task, is_deleted=False).exists())
        child.refresh_from_db()
        self.assertIsNone(child.parent_node_id)
        self.assertFalse(child.task.is_deleted)

    def test_todo_original_survives_rollover_and_materialization(self):
        task = TaskItem.objects.create(content="个人任务", origin_scope="person", origin_user_id="owner-1", personal_work_owner_id="owner-1", created_by_user_id="owner-1")
        self.assertTrue(is_original_todo_position(task, "owner-1", "task", task.pk))
        category = TaskTodoCategory.objects.create(owner_user_id="owner-1", name="物化本体")
        bind_todo_original(task.pk, "owner-1", category.pk)
        task.refresh_from_db()
        self.assertTrue(is_original_todo_position(task, "owner-1", "category", category.pk))
        self.assertFalse(is_original_todo_position(task, "owner-1", "task", task.pk))
        self.assertFalse(is_original_todo_position(task, "viewer-1", "category", category.pk))
        self.assertFalse(is_original_todo_position(task, "owner-1", "category", category.pk, incoming=True))

    def test_global_delete_promotes_dated_children_to_same_parent_and_can_restore(self):
        node = self.node()
        child = self.node("子任务")
        root = TaskTodoCategory.objects.create(owner_user_id="owner-1", name="日期根")
        occurrence = TaskTodoCategory.objects.create(owner_user_id="owner-1", name="任务位置")
        version = TaskTodoTimelineVersion.objects.create(owner_user_id="owner-1", effective_date=date.today(),
            categories=[{"id": str(root.pk), "name": root.name}, {"id": str(occurrence.pk), "name": "任务", "parentId": str(root.pk), "contentTaskId": str(node.task_id)}],
            task_placements={str(child.task_id): {"categoryId": str(occurrence.pk), "sortOrder": 1}})
        changes = delete_todo_positions(node.task_id)
        version.refresh_from_db()
        self.assertEqual(version.task_placements[str(child.task_id)]["categoryId"], str(root.pk))
        self.assertEqual(len(version.categories), 1)
        restore_todo_positions(changes)
        version.refresh_from_db()
        self.assertEqual(len(version.categories), 2)

    def test_migration_prefers_creation_audit_over_current_or_surviving_reference(self):
        original = self.node()
        TaskHistoryLog.objects.create(target_type="task", target_id=str(original.task_id), action="created",
            details={"nodeId": str(original.pk), "location": {"nodeId": str(original.pk), "treeScope": "person", "treeUserId": "owner-1", "treeViewId": str(self.view.pk)}})
        original.tree_view = self.target
        original.tree_user_id = "viewer-1"
        original.is_deleted = True
        original.save()
        ref = TaskTreeNode.objects.create(task=original.task, tree_scope="person", tree_user_id="viewer-1", tree_view=self.target)
        TaskItem.objects.filter(pk=original.task_id).update(source_scope="", original_node=None)
        migration = importlib.import_module("task_management_api.migrations.0054_backfill_task_creation_authority")
        migration.backfill(apps, SimpleNamespace(connection=connection))
        task = TaskItem.objects.get(pk=original.task_id)
        self.assertEqual(task.source_view_id, self.view.pk)
        self.assertEqual(task.original_node_id, original.pk)
        self.assertNotEqual(task.original_node_id, ref.pk)

    def test_only_actual_creator_can_delete_and_admin_has_no_implicit_content_edit(self):
        node = self.node(assignee_user_id='viewer-1')
        TaskUserViewPermission.objects.create(view=self.view, scope_type='employee',
            target_id='viewer-1', permission_level='manage')
        for user, admin in [('viewer-1', False), ('admin-1', True)]:
            request = self.request(user, admin=admin)
            self.assertEqual(p.can_edit_task(request, node.task), not admin)
            self.assertFalse(p.can_manage_task_lifecycle(request, node.task))
            self.assertFalse(p.can_delete_task(request, node.task))
            response = api.task_item(self.request(user, 'delete', {'version': 1}, admin), node.task_id)
            self.assertEqual(response.status_code, 403, response.content)
        node.task.refresh_from_db()
        self.assertFalse(node.task.is_deleted)

    def test_other_creator_personal_work_position_is_always_reference(self):
        task = TaskItem.objects.create(content='他人创建', created_by_user_id='viewer-1',
            personal_work_owner_id='owner-1')
        self.assertFalse(is_original_todo_position(task, 'owner-1', 'task', task.pk))
