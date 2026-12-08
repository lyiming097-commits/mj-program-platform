import uuid
from copy import deepcopy
import json
from unittest.mock import patch

from django.test import TestCase

from . import task_document as graph
from .models import TaskItem, TaskMindMapOperation
from .task_document_service import execute
from .task_document_undo import undo
from .task_permissions import TaskDomainError
from .test_task_document_safety import DocumentFixture, actor


class LocalDocumentEditTests(DocumentFixture, TestCase):
    def create(self, key, text="文本", target="root"):
        return {"action": "create-text", "id": key, "text": text, "targetId": target, "placement": "inside"}

    def test_batch_uses_client_identity_and_one_revision_without_business_tasks(self):
        parent, child = str(uuid.uuid4()), str(uuid.uuid4())
        payload = self.command(action="edit-structure", edits=[self.create(parent), self.create(child, target=parent),
            {"action": "rename-text", "id": parent, "text": "立即改名"},
            {"action": "move", "nodeIds": [child], "targetId": parent, "placement": "after"}])
        result = execute(actor(), payload)
        self.map.refresh_from_db()
        self.assertEqual(self.map.revision, 1)
        self.assertEqual(graph.index(self.map.document)[parent]["text"], "立即改名")
        self.assertEqual(graph.index(self.map.document)[child]["parentId"], "root")
        self.assertFalse(TaskItem.objects.exists())
        self.assertEqual(TaskMindMapOperation.objects.count(), 1)
        self.assertTrue(execute(actor(), payload)["replayed"])
        self.map.refresh_from_db()
        self.assertEqual(self.map.revision, 1)
        self.assertEqual(result["mapVersions"][str(self.map.pk)], 1)

    def test_failed_tail_rolls_back_every_edit_and_receipt(self):
        key = str(uuid.uuid4())
        with self.assertRaises(graph.DocumentError):
            execute(actor(), self.command(action="edit-structure", edits=[self.create(key),
                {"action": "move", "nodeIds": [key], "targetId": key, "placement": "inside"}]))
        self.map.refresh_from_db()
        self.assertEqual(len(self.map.document["nodes"]), 1)
        self.assertFalse(TaskMindMapOperation.objects.exists())

    def test_batch_cannot_change_task_content_or_convert_nodes(self):
        task, key = self.task()
        for edits in ([{"action": "rename-text", "id": key, "text": "非法改任务"}],
                [self.create(key)], [dict(self.create(str(uuid.uuid4())), type="task")],
                [{"action": "delete", "id": key}], [self.create(str(uuid.uuid4()), target="missing")]):
            with self.subTest(edits=edits), self.assertRaises((graph.DocumentError, TaskDomainError)):
                execute(actor(), self.command(action="edit-structure", edits=edits))
        task.refresh_from_db()
        self.assertEqual(task.content, "共享任务")
        self.assertFalse(task.is_deleted)

    def test_readonly_and_stale_versions_are_rejected(self):
        payload = self.command(action="edit-structure", edits=[self.create(str(uuid.uuid4()))])
        with self.assertRaises(TaskDomainError):
            execute(actor("other"), payload)
        execute(actor(), payload)
        payload["operationId"] = str(uuid.uuid4())
        with self.assertRaises(TaskDomainError) as caught:
            execute(actor(), payload)
        self.assertEqual(caught.exception.code, "MAP_REVISION_CONFLICT")

    def test_task_move_checks_hidden_descendants_and_preserves_body(self):
        task, node = self.task()
        key = str(uuid.uuid4())
        edits = [self.create(key), {"action": "move", "nodeIds": [node], "targetId": key, "placement": "inside"}]
        with patch("task_management_api.task_document_service.can_view_task", return_value=False):
            with self.assertRaises(TaskDomainError):
                execute(actor(), self.command(action="edit-structure", edits=edits))
        execute(actor(), self.command(action="edit-structure", edits=edits))
        self.map.refresh_from_db()
        self.assertEqual(graph.index(self.map.document)[node]["parentId"], key)
        task.refresh_from_db()
        self.assertEqual(task.original_document_node_id, node)

    def test_malformed_batches_leave_no_changes(self):
        for edits in (None, [], {}, [None], [{"action": []}], [self.create("not-a-uuid")],
                [self.create(str(uuid.uuid4()))] * 201,
                [{"action": "move", "nodeIds": [None], "targetId": "root", "placement": "inside"}]):
            with self.subTest(edits=str(edits)[:80]), self.assertRaises((graph.DocumentError, TaskDomainError)):
                execute(actor(), self.command(action="edit-structure", edits=edits))
        self.assertFalse(TaskMindMapOperation.objects.exists())

    def test_undo_restores_pre_batch_document(self):
        before = deepcopy(self.map.document)
        result = execute(actor(), self.command(action="edit-structure", edits=[self.create(str(uuid.uuid4()))]))
        undo(actor(), {"token": result["undo"]["token"], "revision": result["revision"], "orgRevision": 1})
        self.map.refresh_from_db()
        self.assertEqual(self.map.document["rootId"], before["rootId"])
        self.assertEqual([dict(row, version=1) for row in self.map.document["nodes"]], before["nodes"])

    def test_http_returns_authorized_document_and_caps_with_atomic_errors(self):
        from .task_document_views import operations
        key = str(uuid.uuid4())
        payload = self.command(action="edit-structure", edits=[self.create(key)])
        response = operations(actor(data=payload))
        self.assertEqual(response.status_code, 200)
        result = json.loads(response.content)
        projected = result["taskMapDocuments"][0]
        self.assertEqual(projected["document"]["nodes"][-1]["id"], key)
        self.assertTrue(projected["nodeCapabilities"][key]["canEditText"])
        payload["operationId"] = str(uuid.uuid4())
        self.assertEqual(operations(actor(data=payload)).status_code, 409)
        self.assertEqual(operations(actor("other", data=payload)).status_code, 403)
        invalid = self.command(action="edit-structure", edits=[{"action": "create-text", "text": "缺少编号"}])
        self.assertEqual(operations(actor(data=invalid)).status_code, 400)
