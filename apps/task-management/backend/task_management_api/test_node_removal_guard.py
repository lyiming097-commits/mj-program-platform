import threading
from datetime import date
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from django.db import close_old_connections, connection, transaction
from django.test import TransactionTestCase

from . import task_views as api
from .models import TaskCompanyTreePermission, TaskHistoryLog, TaskItem, TaskTreeNode, TaskWorkspace, TaskTodoTimelineVersion
from .node_selection_delete import delete_selection
from .node_removal_guard import removal_preview
from .test_mixed_text_tree import MixedTextTreeTests


class RemovalFixtures:
    def label(self, title="待删除标签", **kwargs):
        node = self.make_node(title, **kwargs)
        TaskItem.objects.filter(pk=node.task_id).update(is_task=False, workflow_stage="", pending_action="",
            start_date=None, estimated_completion_date=None, assignee_user_id="", assignee_user_name="")
        node.display_type = "label"
        node.save(update_fields=["display_type"])
        node.refresh_from_db()
        return node

    def sources(self, nodes):
        return [{"kind": "task", "id": str(node.pk), "nodeVersion": node.version,
                 "taskId": str(node.task_id), "taskVersion": node.task.version,
                 "sourceTreeKey": "company"} for node in nodes]

    def prepare(self, nodes, **identity):
        response = removal_preview(self.request("post", "/task-nodes/removal-preview",
            {"sources": self.sources(nodes)}, **identity))
        self.assertEqual(response.status_code, 200, self.payload(response))
        return {"sources": self.sources(nodes), **self.payload(response)}

    def remove(self, payload, **identity):
        return api.task_nodes_batch_remove(self.request("post", "/task-nodes/batch-remove", payload, **identity))

    def bump(self):
        workspace = TaskWorkspace.objects.get(pk=self.workspace.pk)
        api.bump_workspace_revision(workspace, actor_id="admin-1")


class NodeRemovalGuardTests(RemovalFixtures, MixedTextTreeTests):
    def test_unrelated_content_write_allows_preview_and_delete_with_old_revision(self):
        label = self.label()
        sibling = self.make_node("无关兄弟")
        original_revision = self.workspace.revision
        TaskItem.objects.filter(pk=sibling.task_id).update(content="其他同事的新标题", version=2)
        self.bump()
        response = removal_preview(self.request("post", "/preview", {
            "sources": self.sources([label]), "revision": str(original_revision)}))
        self.assertEqual(response.status_code, 200, self.payload(response))
        confirmation = {"sources": self.sources([label]), **self.payload(response)}
        TaskItem.objects.filter(pk=sibling.task_id).update(version=3)
        self.bump()
        result = self.remove(confirmation)
        self.assertEqual(result.status_code, 200, self.payload(result))
        label.refresh_from_db()
        self.assertTrue(label.is_deleted)

    def test_legacy_still_requires_exact_global_revision(self):
        label = self.label()
        self.bump()
        result = self.remove({"sources": self.sources([label]), "revision": "1"})
        self.assertEqual(result.status_code, 409)
        self.assertEqual(self.payload(result)["code"], "REVISION_CONFLICT")

    def test_receipt_does_not_relax_global_delete_endpoint(self):
        label = self.label()
        payload = self.prepare([label])
        self.bump()
        result = delete_selection(self.request("post", "/tree-nodes/batch-delete", payload))
        self.assertEqual(result.status_code, 409)
        self.assertEqual(self.payload(result)["code"], "REVISION_CONFLICT")

    def test_unrelated_branch_and_date_do_not_expand_the_guard_to_entire_view(self):
        parent = self.make_node("父路径")
        label = self.label(parent_node=parent)
        other = self.make_node("另一个根分支")
        day = TaskTodoTimelineVersion.objects.create(owner_user_id="owner-1", effective_date=date(2026, 11, 13),
            date_only=True, categories=[{"id": "42", "contentTaskId": str(label.task_id)}])
        payload = self.prepare([label])
        self.make_node("无关的新任务", parent_node=other)
        day.categories.append({"id": "43", "name": "不相关的标签"})
        day.version += 1
        day.save()
        self.bump()
        result = self.remove(payload)
        self.assertEqual(result.status_code, 200, self.payload(result))
        self.assertFalse(TaskItem.objects.get(pk=label.task_id).is_deleted)

    def test_label_date_position_change_rejects_changed_cleanup_scope(self):
        label = self.label()
        day = TaskTodoTimelineVersion.objects.create(owner_user_id="owner-1", effective_date=date(2026, 11, 13),
            date_only=True, categories=[{"id": "42", "contentTaskId": str(label.task_id)}])
        payload = self.prepare([label])
        day.categories = []
        day.save()
        self.bump()
        result = self.remove(payload)
        self.assertEqual(result.status_code, 409)
        self.assertFalse(TaskTreeNode.objects.get(pk=label.pk).is_deleted)

    def test_guard_checks_full_hidden_children_and_legacy_category_order(self):
        label = self.label()
        text = self.make_text("旧标签下级", parent_node=label)
        payload = self.prepare([label])
        text.sort_order += 10
        text.save()
        result = self.remove(payload)
        self.assertEqual(result.status_code, 409)
        self.assertFalse(TaskTreeNode.objects.get(pk=label.pk).is_deleted)

    def test_preview_cannot_accept_stale_content_or_position_or_identity(self):
        label = self.label()
        originals = self.sources([label])
        for mutation in [lambda rows: rows[0].update(taskVersion=0),
                         lambda rows: rows[0].update(nodeVersion=0),
                         lambda rows: rows[0].update(taskId="999999"),
                         lambda rows: rows[0].pop("taskVersion")]:
            sources = [dict(row) for row in originals]
            mutation(sources)
            response = removal_preview(self.request("post", "/preview", {"sources": sources}))
            self.assertEqual(response.status_code, 409, self.payload(response))

    def test_invalid_or_expired_receipt_selection_and_revision_rejected(self):
        label = self.label()
        confirmation = self.prepare([label])
        for changes in [{"removalToken": "forged"}, {"removalToken": None},
                        {"sources": self.sources([self.label("其他")])},
                        {"revision": "9999999"}, {"revision": "0"}, {"revision": True}]:
            result = self.remove({**confirmation, **changes})
            self.assertEqual(result.status_code, 409, self.payload(result))
        with patch("django.core.signing.time.time", return_value=9999999999):
            self.assertEqual(self.remove(confirmation).status_code, 409)
        self.assertEqual(self.remove(confirmation, user_id="owner-1").status_code, 409)
        self.assertFalse(TaskTreeNode.objects.filter(is_deleted=True).exists())

    def test_affected_child_and_sibling_changes_reject_whole_batch(self):
        for change in ["insert", "remove-child", "move-child", "order", "rename", "convert", "move-parent"]:
            with self.subTest(change=change):
                parent = self.label(change)
                child = self.make_node("下级", parent_node=parent)
                sibling = self.make_node("同级", sort_order=2)
                second = self.label("第二个所选")
                payload = self.prepare([parent, second])
                if change == "insert": self.make_node("隐藏的新下级", parent_node=parent)
                elif change == "remove-child": TaskTreeNode.objects.filter(pk=child.pk).update(is_deleted=True)
                elif change == "move-child": TaskTreeNode.objects.filter(pk=child.pk).update(parent_node=None)
                elif change == "order": TaskTreeNode.objects.filter(pk=sibling.pk).update(sort_order=50)
                elif change == "rename": TaskItem.objects.filter(pk=parent.task_id).update(content="被改名", version=2)
                elif change == "convert": TaskTreeNode.objects.filter(pk=parent.pk).update(display_type="task", version=2)
                else: TaskTreeNode.objects.filter(pk=parent.pk).update(parent_node=sibling, version=2)
                self.bump()
                self.assertEqual(self.remove(payload).status_code, 409)
                self.assertFalse(TaskTreeNode.objects.get(pk=parent.pk).is_deleted)
                self.assertFalse(TaskTreeNode.objects.get(pk=second.pk).is_deleted)

    def test_label_other_position_change_rejects_then_retains_other_content(self):
        label = self.label()
        payload = self.prepare([label])
        other = TaskTreeNode.objects.create(task=label.task, display_type="label", tree_scope="company")
        self.bump()
        self.assertEqual(self.remove(payload).status_code, 409)
        response = self.remove(self.prepare([label]))
        self.assertEqual(response.status_code, 200, self.payload(response))
        self.assertFalse(TaskItem.objects.get(pk=label.task_id).is_deleted)
        self.assertFalse(TaskTreeNode.objects.get(pk=other.pk).is_deleted)

    def test_nested_labels_promote_grandchild_and_undo_restores_all(self):
        parent = self.label()
        middle = self.label("下级标签", parent_node=parent)
        child = self.make_node("保留孙任务", parent_node=middle)
        payload = self.prepare([parent, middle])
        self.bump()
        response = self.remove(payload)
        self.assertEqual(response.status_code, 200, self.payload(response))
        child.refresh_from_db()
        self.assertIsNone(child.parent_node_id)
        self.assertEqual(TaskItem.objects.filter(is_deleted=True).count(), 2)
        response = api.undo_last_operation(self.request("post", "/undo", {"token": self.payload(response)["undo"]["token"]}))
        self.assertEqual(response.status_code, 200, self.payload(response))
        child.refresh_from_db()
        self.assertEqual(child.parent_node_id, middle.pk)
        self.assertFalse(TaskItem.objects.filter(is_deleted=True).exists())

    def test_single_reference_removal_retains_original_and_other_references(self):
        original = self.make_node("本体")
        TaskItem.objects.filter(pk=original.task_id).update(original_node_id=original.pk)
        ref = TaskTreeNode.objects.create(task=original.task, tree_scope="company")
        other = TaskTreeNode.objects.create(task=original.task, tree_scope="company")
        payload = self.prepare([ref])
        self.bump()
        response = api.task_node_item(self.request("delete", "/task-nodes", {
            **payload, "version": ref.version}), ref.pk)
        self.assertEqual(response.status_code, 200, self.payload(response))
        self.assertFalse(TaskItem.objects.get(pk=original.task_id).is_deleted)
        self.assertFalse(TaskTreeNode.objects.get(pk=original.pk).is_deleted)
        self.assertFalse(TaskTreeNode.objects.get(pk=other.pk).is_deleted)
        rejected = removal_preview(self.request("post", "/preview", {"sources": self.sources([original])}))
        self.assertEqual(rejected.status_code, 409, self.payload(rejected))

    def test_permission_revoked_aborts_all_without_audit_or_revision_write(self):
        grant = TaskCompanyTreePermission.objects.create(scope_type="employee", target_id="owner-1", permission_level="manage")
        nodes = [self.label("甲"), self.label("乙")]
        payload = self.prepare(nodes, user_id="owner-1", system_admin=False)
        grant.delete()
        response = self.remove(payload, user_id="owner-1", system_admin=False)
        self.assertIn(response.status_code, (403, 404))
        self.assertFalse(TaskTreeNode.objects.filter(is_deleted=True).exists())
        self.assertFalse(TaskHistoryLog.objects.exists())
        self.assertEqual(TaskWorkspace.objects.get(pk=self.workspace.pk).revision, 1)


class NodeRemovalConcurrencyTests(RemovalFixtures, TransactionTestCase):
    employees = MixedTextTreeTests.employees
    setUp = MixedTextTreeTests.setUp
    request = MixedTextTreeTests.request
    make_task = MixedTextTreeTests.make_task
    make_node = MixedTextTreeTests.make_node
    payload = staticmethod(MixedTextTreeTests.payload)

    def test_waiting_delete_rechecks_committed_child_or_permission_change(self):
        if connection.vendor != "postgresql":
            self.skipTest("requires independent PostgreSQL connections and row locks")
        for mutation in ["child", "permission"]:
            with self.subTest(mutation=mutation):
                grant = TaskCompanyTreePermission.objects.create(scope_type="employee", target_id="owner-1", permission_level="manage")
                label = self.label(mutation)
                payload = self.prepare([label], user_id="owner-1", system_admin=False)
                reached_lock = threading.Event()

                def attempt():
                    close_old_connections()
                    def observe(execute, sql, params, many, context):
                        if TaskWorkspace._meta.db_table in sql and "FOR UPDATE" in sql:
                            reached_lock.set()
                        return execute(sql, params, many, context)
                    try:
                        with connection.execute_wrapper(observe):
                            result = self.remove(payload, user_id="owner-1", system_admin=False)
                            return result.status_code, self.payload(result)
                    finally:
                        connection.close()

                with ThreadPoolExecutor(max_workers=1) as executor:
                    with transaction.atomic():
                        TaskWorkspace.objects.select_for_update().get(pk=self.workspace.pk)
                        if mutation == "child": self.make_node("并发新下级", parent_node=label)
                        else: grant.delete()
                        self.bump()
                        future = executor.submit(attempt)
                        self.assertTrue(reached_lock.wait(10), "delete must reach the held workspace lock")
                    status, body = future.result(timeout=15)
                self.assertIn(status, (403, 404) if mutation == "permission" else (409,), body)
                self.assertFalse(TaskTreeNode.objects.get(pk=label.pk).is_deleted)
                self.assertFalse(TaskHistoryLog.objects.exists())
                TaskCompanyTreePermission.objects.filter(pk=grant.pk).delete()
