"""Lifecycle materialization must not strand a task behind another map's quota."""
from copy import deepcopy
from datetime import timedelta
from unittest.mock import patch
import uuid

from django.test import TestCase
from django.utils import timezone

from . import task_document as graph
from .models import TaskItem, TaskMindMapDocument, TaskMindMapOperation
from .task_document_daily import carry
from .task_document_service import execute
from .task_document_undo import undo
from .task_document_views import projection
from .test_task_document_safety import DocumentFixture, actor


class TaskDocumentCapacityTests(DocumentFixture, TestCase):
    def full_reference_map(self, task, *, kind="memo", slack=16):
        data = graph.insert(graph.new_document(), [
            {"id": "filler", "parentId": "", "type": "text", "text": ""},
            {"id": "ref", "parentId": "", "type": "reference", "taskId": str(task.pk)},
            {"id": "child", "parentId": "ref", "type": "text", "text": "保留下级"},
        ], target_id="root")
        graph.index(data)["filler"]["text"] = "x" * (graph.MAX_BYTES - graph.encoded_bytes(data) - slack)
        graph.validate(data)
        return TaskMindMapDocument.objects.create(key=f"{kind}:me", kind=kind, scope="person",
            owner_user_id="me", task_ids=graph.task_ids(data), document=data)

    def command_for(self, document, **values):
        document.refresh_from_db()
        return {"operationId": str(uuid.uuid4()), "mapId": str(document.pk),
            "mapVersions": {str(document.pk): document.revision}, "orgRevision": 1, **values}

    def retire(self, task, original):
        return execute(actor(), self.command(action="delete", nodeIds=[original],
            taskVersions={str(task.pk): task.version}))

    def test_actual_eight_megabyte_map_keeps_full_title_and_undo(self):
        task, original = self.task('完整标题\\换行\n' * 80)
        other = self.full_reference_map(task)
        before = deepcopy(other.document)
        result = self.retire(task, original)
        other.refresh_from_db()
        task.refresh_from_db()
        row = graph.index(other.document)["ref"]
        self.assertTrue(task.is_deleted)
        self.assertEqual(row["text"], task.content)
        self.assertNotIn("taskId", row)
        self.assertGreater(graph.encoded_bytes(other.document), graph.MAX_BYTES)
        self.assertLessEqual(graph.capacity_bytes(other.document), graph.MAX_BYTES)
        self.assertEqual(graph.index(other.document)["child"]["parentId"], "ref")
        visible = projection(actor(), other, self.workspace)
        self.assertNotIn(graph.DETACHED_TEXT_BYTES, graph.index(visible["document"])["ref"].get("meta", {}))
        undo(actor(), {"token": result["undo"]["token"], "orgRevision": 1})
        other.refresh_from_db()
        restored = deepcopy(other.document)
        for row in restored["nodes"]:
            row.pop("version", None)
        for row in before["nodes"]:
            row.pop("version", None)
        self.assertEqual(restored, before)

    @patch.object(graph, "MAX_BYTES", 2048)
    def test_allowance_does_not_subsidize_new_content_and_failed_write_rolls_back(self):
        task, original = self.task("标题" * 250)
        other = self.full_reference_map(task)
        self.retire(task, original)
        execute(actor(), self.command_for(other, action="rename", nodeIds=["ref"], text="短标题"))
        before = self.command_for(other, action="rename", nodeIds=["ref"], text=task.content + "x" * 100)
        receipts = TaskMindMapOperation.objects.count()
        with self.assertRaises(graph.DocumentError):
            execute(actor(), before)
        other.refresh_from_db()
        self.assertEqual(graph.index(other.document)["ref"]["text"], "短标题")
        self.assertEqual(TaskMindMapOperation.objects.count(), receipts)
        with self.assertRaises(graph.DocumentError):
            execute(actor(), self.command_for(other, action="create", type="text", text="x" * 200,
                meta={graph.DETACHED_TEXT_BYTES: 999999}))
        other.refresh_from_db()
        self.assertEqual(len(other.document["nodes"]), 4)

    @patch.object(graph, "MAX_BYTES", 2048)
    def test_reference_only_conversion_and_new_task_do_not_restore_old_identity(self):
        task, _ = self.task("长标题" * 200)
        other = self.full_reference_map(task)
        execute(actor(), self.command_for(other, action="convert", nodeIds=["ref"], type="text"))
        task.refresh_from_db()
        self.assertFalse(task.is_deleted)
        other.refresh_from_db()
        self.assertIn(graph.DETACHED_TEXT_BYTES, graph.index(other.document)["ref"]["meta"])
        execute(actor(), self.command_for(other, action="convert", nodeIds=["ref"], type="task"))
        other.refresh_from_db()
        row = graph.index(other.document)["ref"]
        self.assertNotEqual(row["taskId"], str(task.pk))
        self.assertNotIn(graph.DETACHED_TEXT_BYTES, row.get("meta", {}))
        self.assertEqual(TaskItem.objects.get(pk=row["taskId"]).content, task.content)

    @patch.object(graph, "MAX_BYTES", 2048)
    def test_copy_cannot_clone_allowance_but_actual_transfer_keeps_it(self):
        task, original = self.task("原文" * 400)
        other = self.full_reference_map(task)
        self.retire(task, original)
        other.refresh_from_db()
        copies = graph.copy_branch(other.document, ["ref"])
        self.assertNotIn(graph.DETACHED_TEXT_BYTES, copies[0].get("meta", {}))
        self.map.refresh_from_db()
        command = self.command_for(other, action="transfer", nodeIds=["ref"], destinationMapId=str(self.map.pk))
        command["mapVersions"][str(self.map.pk)] = self.map.revision
        result = execute(actor(), command)
        self.map.refresh_from_db()
        row = graph.index(self.map.document)[result["nodeIds"][0]]
        self.assertEqual(row["text"], task.content)
        self.assertIn(graph.DETACHED_TEXT_BYTES, row["meta"])
        undo(actor(), {"token": result["undo"]["token"], "orgRevision": 1})
        other.refresh_from_db()
        self.assertEqual(graph.index(other.document)["ref"]["text"], task.content)

    @patch.object(graph, "MAX_BYTES", 4096)
    def test_daily_carry_keeps_retained_text_capacity(self):
        task, original = self.task("上下文" * 600)
        source = self.full_reference_map(task, kind="daily", slack=200)
        source.effective_date = timezone.localdate() - timedelta(days=1)
        source.save(update_fields=["effective_date"])
        # Build an existing unfinished child, avoiding any creation in past dates.
        child_task, child_node = self.task("未完成子任务")
        source.document["nodes"].append({"id": child_node, "parentId": "ref", "type": "task", "taskId": str(child_task.pk)})
        source.task_ids = graph.task_ids(source.document)
        source.save(update_fields=["document", "task_ids"])
        TaskItem.objects.filter(pk=child_task.pk).update(original_document=source, original_document_node_id=child_node)
        self.map.refresh_from_db()
        self.map.document = graph.remove(self.map.document, [child_node])
        self.map.task_ids = graph.task_ids(self.map.document)
        self.map.save(update_fields=["document", "task_ids"])
        self.retire(task, original)
        source.refresh_from_db()
        child_task.refresh_from_db()
        target = TaskMindMapDocument.objects.create(key="daily:me:today", kind="daily", scope="person",
            owner_user_id="me", effective_date=timezone.localdate(), document=graph.new_document())
        self.assertTrue(carry(source, target, [child_node], {str(child_task.pk): child_task},
            boundary=timezone.localdate(), actor="me"))
        target.refresh_from_db()
        text = next(row for row in target.document["nodes"] if row.get("text") == task.content)
        self.assertIn(graph.DETACHED_TEXT_BYTES, text["meta"])
        self.assertEqual(graph.index(target.document)[child_node]["parentId"], text["id"])

    def test_invalid_allowance_and_normal_oversize_are_rejected(self):
        for allowance in (True, -1, "100", None):
            data = graph.new_document()
            data["nodes"][0]["meta"] = {graph.DETACHED_TEXT_BYTES: allowance}
            with self.subTest(allowance=allowance), self.assertRaises(graph.DocumentError):
                graph.validate(data)
        data = graph.new_document("x" * 4096)
        with patch.object(graph, "MAX_BYTES", 2048), self.assertRaises(graph.DocumentError):
            graph.validate(data)

    @patch.object(graph, "MAX_BYTES", 8192)
    def test_full_map_deletion_promotes_children_to_longer_parent_without_growth(self):
        task, original = self.task()
        data = graph.new_document()
        data["nodes"].extend([
            {"id": "long-parent-" + "x" * 100, "parentId": "root", "type": "text", "text": "父级"},
            {"id": "a", "parentId": "long-parent-" + "x" * 100, "type": "task", "taskId": str(task.pk)},
            *[{"id": f"child-{index}", "parentId": "a", "type": "text", "text": ""} for index in range(40)],
            {"id": "filler", "parentId": "root", "type": "text", "text": ""},
        ])
        graph.index(data)["filler"]["text"] = "x" * (graph.MAX_BYTES - graph.capacity_bytes(data))
        self.assertEqual(graph.capacity_bytes(graph.validate(data)), graph.MAX_BYTES)
        self.map.document = data
        self.map.task_ids = graph.task_ids(data)
        self.map.save(update_fields=["document", "task_ids"])
        TaskItem.objects.filter(pk=task.pk).update(original_document_node_id="a")
        task.refresh_from_db()
        result = self.retire(task, "a")
        self.map.refresh_from_db()
        self.assertNotIn("a", graph.index(self.map.document))
        self.assertTrue(all(row["parentId"] == "long-parent-" + "x" * 100
            for row in self.map.document["nodes"] if row["id"].startswith("child-")))
        undo(actor(), {"token": result["undo"]["token"], "orgRevision": 1})
        self.map.refresh_from_db()
        self.assertEqual(graph.index(self.map.document)["child-0"]["parentId"], "a")
