from django.test import TestCase

from . import task_document as graph
from .models import TaskItem, TaskMindMapDocument, TaskMindMapOperation
from .task_document_service import execute
from .task_document_undo import undo
from .task_permissions import TaskDomainError
from .test_task_document_safety import DocumentFixture, actor


class TaskDocumentRedoTests(DocumentFixture, TestCase):
    def add(self, title):
        return execute(actor(), self.command(action="create", type="text", text=title))["undo"]["token"]

    def reverse(self, token, *continuations):
        return undo(actor(), {"token": token, "continuationTokens": list(continuations), "orgRevision": 1})

    def titles(self):
        self.map.refresh_from_db()
        return [row["text"] for row in self.map.document["nodes"] if row["id"] != "root"]

    def test_three_undos_and_three_redos_keep_exact_order_with_new_versions(self):
        a, b, c = [self.add(title) for title in ("A", "B", "C")]
        redo_c = self.reverse(c, a, b)["inverse"]["token"]
        self.assertEqual(self.titles(), ["A", "B"])
        redo_b = self.reverse(b, a, redo_c)["inverse"]["token"]
        self.assertEqual(self.titles(), ["A"])
        redo_a = self.reverse(a, redo_b, redo_c)["inverse"]["token"]
        self.assertEqual(self.titles(), [])
        undo_a = self.reverse(redo_a, redo_b, redo_c)["inverse"]["token"]
        undo_b = self.reverse(redo_b, undo_a, redo_c)["inverse"]["token"]
        undo_c = self.reverse(redo_c, undo_a, undo_b)["inverse"]["token"]
        self.assertEqual(self.titles(), ["A", "B", "C"])
        self.assertEqual(self.map.revision, 9)
        self.reverse(undo_c, undo_a, undo_b)
        self.assertEqual(self.titles(), ["A", "B"])

    def test_new_branch_after_two_undos_keeps_one_previous_undo(self):
        a, b, c = [self.add(title) for title in ("A", "B", "C")]
        redo_c = self.reverse(c, a, b)["inverse"]["token"]
        self.reverse(b, a, redo_c)
        d = self.add("D")
        self.reverse(d, a)
        self.reverse(a)
        self.assertEqual(self.titles(), [])
        with self.assertRaises(TaskDomainError) as caught:
            self.reverse(redo_c)
        self.assertEqual(caught.exception.code, "UNDO_STATE_CONFLICT")

    def test_retry_reuses_same_inverse_and_does_not_repeat_write(self):
        token = self.add("A")
        first = self.reverse(token)
        count = TaskMindMapOperation.objects.count()
        again = self.reverse(token)
        self.assertTrue(again["replayed"])
        self.assertEqual(again["inverse"], first["inverse"])
        self.assertEqual(TaskMindMapOperation.objects.count(), count)
        self.assertEqual(self.titles(), [])

    def test_continuation_cannot_forgive_unrelated_document_write(self):
        a = self.add("A")
        self.add("external")
        c = self.add("C")
        self.reverse(c, a)
        with self.assertRaises(TaskDomainError) as caught:
            self.reverse(a)
        self.assertEqual(caught.exception.code, "UNDO_STATE_CONFLICT")
        self.assertEqual(self.titles(), ["A", "external"])

    def test_redo_rechecks_actor_permission_and_later_edits(self):
        token = self.add("A")
        inverse = self.reverse(token)["inverse"]["token"]
        with self.assertRaises(TaskDomainError) as caught:
            undo(actor("other"), {"token": inverse, "orgRevision": 1})
        self.assertEqual(caught.exception.code, "UNDO_FORBIDDEN")
        self.add("later")
        with self.assertRaises(TaskDomainError):
            self.reverse(inverse)
        self.assertEqual(self.titles(), ["later"])

    def test_task_creation_undo_redo_restores_same_business_identity(self):
        result = execute(actor(), self.command(action="create", type="task", task={"content": "本体"}))
        task = TaskItem.objects.get(pk=result["taskId"])
        inverse = self.reverse(result["undo"]["token"])["inverse"]["token"]
        task.refresh_from_db()
        self.assertTrue(task.is_deleted)
        self.reverse(inverse)
        task.refresh_from_db()
        self.map.refresh_from_db()
        self.assertFalse(task.is_deleted)
        self.assertEqual(TaskItem.objects.count(), 1)
        self.assertEqual(graph.index(self.map.document)[task.original_document_node_id]["taskId"], str(task.pk))

    def test_invalid_continuations_cannot_mutate_documents(self):
        token = self.add("A")
        for values in (None, "bad", ["bad"], [token] * 7):
            with self.subTest(values=values), self.assertRaises(TaskDomainError):
                undo(actor(), {"token": token, "continuationTokens": values, "orgRevision": 1})
        self.assertEqual(self.titles(), ["A"])

    def test_cross_document_transfer_continues_both_revisions_and_keeps_body_pointer(self):
        created = execute(actor(), self.command(action="create", type="task", task={"content": "本体"}))
        self.map.refresh_from_db()
        destination = TaskMindMapDocument.objects.create(key="memo:me", kind="memo", scope="person",
            owner_user_id="me", document=graph.new_document())
        moved = execute(actor(), self.command(action="transfer", nodeIds=created["nodeIds"],
            destinationMapId=str(destination.pk), mapVersions={str(self.map.pk): self.map.revision,
                str(destination.pk): destination.revision}))
        redo_move = self.reverse(moved["undo"]["token"], created["undo"]["token"])["inverse"]["token"]
        redo_create = self.reverse(created["undo"]["token"], redo_move)["inverse"]["token"]
        undo_create = self.reverse(redo_create, redo_move)["inverse"]["token"]
        self.reverse(redo_move, undo_create)
        task = TaskItem.objects.get(pk=created["taskId"])
        destination.refresh_from_db()
        self.assertEqual(task.original_document_id, destination.pk)
        self.assertEqual(graph.index(destination.document)[task.original_document_node_id]["taskId"], str(task.pk))

    def test_cross_document_redo_rejects_edit_to_either_document_atomically(self):
        created = execute(actor(), self.command(action="create", type="text", text="标签"))
        self.map.refresh_from_db()
        destination = TaskMindMapDocument.objects.create(key="memo:me", kind="memo", scope="person",
            owner_user_id="me", document=graph.new_document())
        moved = execute(actor(), self.command(action="transfer", nodeIds=created["nodeIds"],
            destinationMapId=str(destination.pk), mapVersions={str(self.map.pk): self.map.revision,
                str(destination.pk): destination.revision}))
        inverse = self.reverse(moved["undo"]["token"])["inverse"]["token"]
        destination.refresh_from_db()
        execute(actor(), {**self.command(action="create", type="text", text="后续修改"),
            "mapId": str(destination.pk), "mapVersions": {str(destination.pk): destination.revision}})
        self.map.refresh_from_db()
        before = self.map.document
        with self.assertRaises(TaskDomainError) as caught:
            self.reverse(inverse)
        self.assertEqual(caught.exception.code, "UNDO_STATE_CONFLICT")
        self.map.refresh_from_db()
        self.assertEqual(self.map.document, before)
