"""Regressions found by the second document API boundary audit."""
import json
import uuid

from django.test import RequestFactory, TestCase
from django.db import transaction

from . import task_document as graph
from .models import TaskItem, TaskMindMapDocument, TaskMindMapOperation, TaskUserView, TaskUserViewPermission
from .task_document_service import execute
from .task_permissions import TaskDomainError
from .test_task_document_safety import DocumentFixture, actor


class TaskDocumentDeepSafetyTests(DocumentFixture, TestCase):
    def test_nonrecursive_copy_and_reference_do_not_require_hidden_descendant_content(self):
        secret = TaskItem.objects.create(content="不可见下级", created_by_user_id="other", source_scope="person",
            source_user_id="other", origin_scope="person", origin_user_id="other")
        self.map.document = graph.insert(self.map.document, [
            {"id": "note", "parentId": "", "type": "text", "text": "我自己的文字"},
            {"id": "secret", "parentId": "note", "type": "reference", "taskId": str(secret.pk)},
        ], target_id="root")
        self.map.task_ids = [str(secret.pk)]
        self.map.save()
        for action in ("copy", "reference"):
            with self.subTest(action=action):
                result = execute(actor(), self.command(action=action, nodeIds=["note"], recursive=False))
                self.map.refresh_from_db()
                self.assertEqual(len(result["nodeIds"]), 1)
                row = graph.index(self.map.document)[result["nodeIds"][0]]
                self.assertEqual((row["type"], row["text"]), ("text", "我自己的文字"))
                self.assertEqual(graph.descendants(self.map.document, result["nodeIds"], include_roots=False), set())
        self.assertEqual(TaskItem.objects.count(), 1)

    def test_delete_task_rejects_a_source_position_of_a_different_task(self):
        first, _ = self.task("任务一")
        second, second_node = self.task("任务二")
        body = {"operationId": str(uuid.uuid4()), "orgRevision": 1, "method": "deleteTask",
            "args": [str(first.pk), {"sourceNodeId": f"map:{self.map.pk}:{second_node}", "version": first.version}],
            "context": {"mapVersions": {str(self.map.pk): self.map.revision},
                "taskVersions": {str(first.pk): first.version, str(second.pk): second.version}}}
        with self.assertRaises(TaskDomainError):
            execute(actor(), body)
        self.assertEqual(TaskItem.objects.filter(is_deleted=False).count(), 2)
        self.assertEqual(TaskMindMapOperation.objects.count(), 2)

    def test_delete_task_from_matching_reference_removes_body_and_keeps_reference_as_text(self):
        task, original = self.task()
        reference = execute(actor(), self.command(action="create", type="reference", taskId=str(task.pk)))
        self.map.refresh_from_db()
        body = {"operationId": str(uuid.uuid4()), "orgRevision": 1, "method": "deleteTask",
            "args": [str(task.pk), {"sourceNodeId": f"map:{self.map.pk}:{reference['nodeIds'][0]}", "version": task.version}],
            "context": {"mapVersions": {str(self.map.pk): self.map.revision}, "taskVersions": {str(task.pk): task.version}}}
        execute(actor(), body)
        self.map.refresh_from_db()
        self.assertNotIn(original, graph.index(self.map.document))
        self.assertEqual(graph.index(self.map.document)[reference["nodeIds"][0]]["text"], task.content)
        self.assertTrue(TaskItem.objects.get(pk=task.pk).is_deleted)

    def test_undo_removed_reference_cannot_restore_a_later_deleted_task(self):
        from .task_document_undo import undo
        task, original = self.task()
        memo = TaskMindMapDocument.objects.create(key="memo:me", kind="memo", scope="person", owner_user_id="me",
            document=graph.new_document("备忘录"))
        reference = execute(actor(), {"operationId": str(uuid.uuid4()), "orgRevision": 1,
            "mapId": str(memo.pk), "mapVersions": {str(memo.pk): 0}, "action": "create", "type": "reference", "taskId": str(task.pk)})
        removed = execute(actor(), {"operationId": str(uuid.uuid4()), "orgRevision": 1,
            "mapId": str(memo.pk), "mapVersions": {str(memo.pk): 1}, "action": "remove", "nodeIds": reference["nodeIds"]})
        execute(actor(), self.command(action="delete", nodeIds=[original], taskVersions={str(task.pk): task.version}))
        with self.assertRaises(TaskDomainError) as caught:
            undo(actor(), {"token": removed["undo"]["token"], "orgRevision": 1})
        self.assertEqual(caught.exception.code, "UNDO_STATE_CONFLICT")
        memo.refresh_from_db()
        self.assertEqual(len(memo.document["nodes"]), 1)

    def test_pool_action_container_is_a_client_error(self):
        for action in ([], {}, ["arrange"]):
            with self.subTest(action=action), self.assertRaises(TaskDomainError):
                execute(actor(), {"operationId": str(uuid.uuid4()), "orgRevision": 1,
                    "method": "changeTaskPool", "args": [{"action": action}], "context": {"mapVersions": {}}})
        self.assertFalse(TaskMindMapOperation.objects.exists())

    def test_invalid_conversion_and_creation_types_never_create_business_tasks(self):
        self.map.document = graph.insert(self.map.document, [
            {"id": "note", "parentId": "", "type": "text", "text": "仅文本"},
        ], target_id="root")
        self.map.save()
        position = f"text:{self.map.pk}:note"
        for invalid_type in (None, [], {}, "archive"):
            cases = [
                ("convertSelectedNodes", [[position], invalid_type]),
                ("setNodePresentation", [position, invalid_type]),
                ("createTask", [{"content": "无效类型", "displayType": invalid_type}]),
            ]
            for method, args in cases:
                with self.subTest(method=method, invalid_type=invalid_type), transaction.atomic():
                    try:
                        with self.assertRaises(TaskDomainError):
                            execute(actor(), {"operationId": str(uuid.uuid4()), "orgRevision": 1,
                                "method": method, "args": args,
                                "context": {"mapVersions": {str(self.map.pk): self.map.revision}}})
                    finally:
                        transaction.set_rollback(True)
        self.assertFalse(TaskItem.objects.exists())
        self.assertFalse(TaskMindMapOperation.objects.exists())

    def test_undo_reference_removal_allows_later_task_content_edit(self):
        from .task_document_undo import undo
        task, _ = self.task()
        reference = execute(actor(), self.command(action="create", type="reference", taskId=str(task.pk)))
        removed = execute(actor(), self.command(action="remove", nodeIds=reference["nodeIds"]))
        TaskItem.objects.filter(pk=task.pk).update(content="更新后的任务", version=2)
        undo(actor(), {"token": removed["undo"]["token"], "orgRevision": 1})
        self.map.refresh_from_db()
        task.refresh_from_db()
        self.assertIn(reference["nodeIds"][0], graph.index(self.map.document))
        self.assertEqual((task.content, task.version), ("更新后的任务", 2))

    def test_undo_reference_removal_cannot_restore_revoked_task_access(self):
        from .task_document_undo import undo
        from .task_permissions import can_view_task
        view = TaskUserView.objects.create(owner_user_id="other", name="来源视图")
        source = TaskMindMapDocument.objects.create(key=f"view:{view.pk}", kind="tree", scope="person",
            owner_user_id="other", view=view, document=graph.new_document())
        created = execute(actor("other"), {"operationId": str(uuid.uuid4()), "orgRevision": 1,
            "mapId": str(source.pk), "mapVersions": {str(source.pk): 0}, "action": "create",
            "type": "task", "task": {"content": "曾可见的任务"}})
        task = TaskItem.objects.get(pk=created["taskId"])
        grant = TaskUserViewPermission.objects.create(view=view, permission_level="view",
            scope_type="employee", target_id="me")
        reference = execute(actor(), self.command(action="create", type="reference", taskId=str(task.pk)))
        removed = execute(actor(), self.command(action="remove", nodeIds=reference["nodeIds"]))
        grant.delete()
        self.assertFalse(can_view_task(actor(), TaskItem.objects.get(pk=task.pk), self.workspace))
        with self.assertRaises(TaskDomainError) as caught:
            undo(actor(), {"token": removed["undo"]["token"], "orgRevision": 1})
        self.assertEqual(caught.exception.code, "UNDO_FORBIDDEN")
        self.map.refresh_from_db()
        self.assertEqual(len(self.map.document["nodes"]), 1)
        self.assertIsNone(TaskMindMapOperation.objects.get(
            operation_id=removed["undo"]["token"][4:]).undone_at)

    def test_existing_hidden_reference_does_not_block_unrelated_text_undo(self):
        from .task_document_undo import undo
        secret = TaskItem.objects.create(content="不可见任务", created_by_user_id="other", source_scope="person",
            source_user_id="other", origin_scope="person", origin_user_id="other")
        self.map.document = graph.insert(self.map.document, [
            {"id": "hidden", "parentId": "", "type": "reference", "taskId": str(secret.pk)},
        ], target_id="root")
        self.map.task_ids = [str(secret.pk)]
        self.map.save()
        created = execute(actor(), self.command(action="create", type="text", text="独立笔记"))
        undo(actor(), {"token": created["undo"]["token"], "orgRevision": 1})
        self.map.refresh_from_db()
        self.assertEqual(set(graph.index(self.map.document)), {"root", "hidden"})

    def test_deep_json_is_rejected_by_api_instead_of_crashing_guard(self):
        from .task_document_guard import DocumentStorageWriteGuard
        from .task_document_views import operations
        body = '{"nested":' + '[' * 1500 + '0' + ']' * 1500 + '}'
        request = RequestFactory().post("/api/task-management/task-maps/operations", body, content_type="application/json")
        request.auth_user_id = request.auth_actor_user_id = "me"
        response = DocumentStorageWriteGuard(operations)(request)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(json.loads(response.content)["code"], "INVALID_JSON")
