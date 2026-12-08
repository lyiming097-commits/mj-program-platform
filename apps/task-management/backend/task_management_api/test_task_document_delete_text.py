"""Deleting a body preserves every reference branch as independent text."""
from copy import deepcopy
from datetime import date
from unittest.mock import patch

from django.test import TestCase

from . import task_document as graph
from .models import TaskItem, TaskMindMapDocument, TaskMindMapOperation, TaskPersonalArchive
from .task_document_service import execute, _write
from .task_document_undo import undo
from .task_permissions import TaskDomainError
from .test_task_document_safety import DocumentFixture, actor


class TaskDocumentDeleteTextTests(DocumentFixture, TestCase):
    def attach(self, task, kind="memo", owner="me"):
        return TaskMindMapDocument.objects.create(key=f"{kind}:{owner}", kind=kind, scope="person",
            owner_user_id=owner, effective_date=date(2026, 11, 20) if kind == "daily" else None,
            task_ids=[str(task.pk)], document=graph.insert(graph.new_document(), [
                {"id": "before", "parentId": "", "type": "text", "text": "前"},
                {"id": "ref", "parentId": "", "type": "reference", "taskId": str(task.pk), "version": 4},
                {"id": "child", "parentId": "ref", "type": "text", "text": "下级"},
                {"id": "after", "parentId": "", "type": "text", "text": "后"},
            ], target_id="root"))

    def delete(self, task, original, **changes):
        return execute(actor(), self.command(action="delete", nodeIds=[original],
            taskVersions={str(task.pk): task.version}, **changes))

    def test_all_maps_keep_reference_identity_order_children_and_undo(self):
        task, original = self.task("保留标题")
        child = execute(actor(), self.command(action="create", type="task", targetId=original,
            task={"content": "独立子任务"}))
        documents = [self.attach(task, kind) for kind in ("memo", "daily", "pool", "tree")]
        before = {str(doc.pk): deepcopy(doc.document) for doc in documents}
        archive = TaskPersonalArchive.objects.create(owner_user_id="me", records=[
            {"id": "snapshot", "taskId": str(task.pk), "snapshot": {"content": "冻结标题"}}])
        archived = deepcopy(archive.records)
        body = self.command(action="delete", nodeIds=[original], taskVersions={str(task.pk): task.version})
        result = execute(actor(), body)
        self.assertTrue(execute(actor(), body)["replayed"])
        self.map.refresh_from_db()
        self.assertNotIn(original, graph.index(self.map.document))
        self.assertEqual(graph.index(self.map.document)[child["nodeIds"][0]]["parentId"], "root")
        self.assertFalse(TaskItem.objects.get(pk=child["taskId"]).is_deleted)
        task.refresh_from_db()
        self.assertTrue(task.is_deleted)
        self.assertIsNone(task.original_document_id)
        for doc in documents:
            doc.refresh_from_db()
            expected = deepcopy(before[str(doc.pk)])
            row = graph.index(expected)["ref"]
            row.pop("taskId")
            row.update(type="text", text=task.content, version=5)
            self.assertEqual(doc.document, expected)
            self.assertEqual(doc.task_ids, [])
        archive.refresh_from_db()
        self.assertEqual(archive.records, archived)
        undo(actor(), {"token": result["undo"]["token"], "orgRevision": 1})
        task.refresh_from_db()
        self.assertFalse(task.is_deleted)
        for doc in documents:
            doc.refresh_from_db()
            self.assertEqual(graph.index(doc.document)["ref"]["taskId"], str(task.pk))
            self.assertEqual(graph.index(doc.document)["child"]["parentId"], "ref")

    def test_batch_body_wins_over_selected_reference_but_other_selected_reference_is_removed(self):
        task, original = self.task()
        reference = execute(actor(), self.command(action="create", type="reference", taskId=str(task.pk)))["nodeIds"][0]
        other, _ = self.task("另一个任务")
        unrelated = execute(actor(), self.command(action="create", type="reference", taskId=str(other.pk)))["nodeIds"][0]
        execute(actor(), self.command(action="delete", nodeIds=[reference, unrelated, original],
            taskVersions={str(task.pk): task.version}))
        self.map.refresh_from_db()
        rows = graph.index(self.map.document)
        self.assertNotIn(original, rows)
        self.assertNotIn(unrelated, rows)
        self.assertEqual(rows[reference]["text"], task.content)
        self.assertFalse(TaskItem.objects.get(pk=other.pk).is_deleted)

    def test_failure_after_first_document_write_rolls_back_task_all_documents_and_receipt(self):
        task, original = self.task()
        other = self.attach(task)
        snapshots = {str(doc.pk): deepcopy(doc.document) for doc in (self.map, other)}
        receipt_count = TaskMindMapOperation.objects.count()
        calls = 0

        def fail_second(*args):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise TaskDomainError("模拟保存失败", code="TEST_WRITE_FAILED")
            return _write(*args)

        with patch("task_management_api.task_document_service._write", side_effect=fail_second), self.assertRaises(TaskDomainError):
            self.delete(task, original)
        self.assertEqual(calls, 2)
        self.assertFalse(TaskItem.objects.get(pk=task.pk).is_deleted)
        self.assertEqual(TaskMindMapOperation.objects.count(), receipt_count)
        for doc in (self.map, other):
            doc.refresh_from_db()
            self.assertEqual(doc.document, snapshots[str(doc.pk)])

    def test_later_text_edit_blocks_undo_and_text_to_task_creates_new_identity(self):
        task, original = self.task()
        other = self.attach(task)
        result = self.delete(task, original)
        other.refresh_from_db()
        execute(actor(), {**self.command(action="rename", nodeIds=["ref"], text="独立修改"),
            "mapId": str(other.pk), "mapVersions": {str(other.pk): other.revision}})
        with self.assertRaises(TaskDomainError) as caught:
            undo(actor(), {"token": result["undo"]["token"], "orgRevision": 1})
        self.assertEqual(caught.exception.code, "UNDO_STATE_CONFLICT")
        other.refresh_from_db()
        execute(actor(), {**self.command(action="convert", type="task", nodeIds=["ref"]),
            "mapId": str(other.pk), "mapVersions": {str(other.pk): other.revision}})
        other.refresh_from_db()
        new_id = graph.index(other.document)["ref"]["taskId"]
        self.assertNotEqual(new_id, str(task.pk))
        self.assertEqual(TaskItem.objects.get(pk=new_id).content, "独立修改")

    def test_unauthorized_reference_becomes_blank_text_without_losing_children(self):
        task, original = self.task("撤权后不可泄露")
        other = self.attach(task, owner="other")
        self.delete(task, original)
        other.refresh_from_db()
        self.assertEqual(graph.index(other.document)["ref"]["text"], "")
        self.assertEqual(graph.index(other.document)["child"]["parentId"], "ref")
