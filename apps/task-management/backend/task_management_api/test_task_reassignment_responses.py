"""Reassignment responses refresh detached text maps without leaking other owners."""
import json
from unittest.mock import patch

from django.test import TestCase

from . import task_views as api, task_document as graph
from . import test_task_acceptance_references as references
from .models import TaskItem
from .node_selection_actions import update_selected_tasks
from .task_document_service import execute
from .test_task_document_safety import DocumentFixture, actor


class TaskReassignmentResponseTests(DocumentFixture, TestCase):
    assigned = references.TaskAcceptanceReferenceTests.assigned
    receiver = references.TaskAcceptanceReferenceTests.receiver
    command_for = references.TaskAcceptanceReferenceTests.command_for

    def edit(self, task, *, user="other", bulk=False):
        self.workspace.refresh_from_db()
        context = {"orgRevision": 1, "revision": self.workspace.revision}
        if bulk:
            response = update_selected_tasks(actor(user, data={**context,
                "tasks": [{"id": str(task.pk), "version": task.version}], "changes": {"assigneeUserIds": ["me"]}}))
        else:
            response = api.task_item(actor(user, method="patch", data={**context, "version": task.version,
                "assigneeUserIds": ["me"]}), task.pk)
        self.assertEqual(response.status_code, 200, response.content)
        return json.loads(response.content)

    def test_single_reassignment_returns_latest_own_text_map_and_no_new_task_details(self):
        task, _ = self.assigned()
        document = self.receiver(task)
        result = self.edit(task)
        document.refresh_from_db()
        self.assertIsNone(result["item"])
        self.assertIsNone(result["task"])
        self.assertEqual(result["unavailableTaskIds"], [str(task.pk)])
        self.assertEqual(result["documentStorageVersion"], 1)
        self.assertEqual(result["mapVersions"], {str(document.pk): document.revision})
        self.assertEqual(result["tasks"], [])
        projected = result["taskMapDocuments"][0]
        self.assertEqual(projected["id"], str(document.pk))
        row = graph.index(projected["document"])["ref"]
        self.assertEqual((row["type"], row["text"]), ("text", "原来的标题"))
        self.assertNotIn("taskId", row)
        self.assertNotIn("机密正文", json.dumps(result, ensure_ascii=False))
        # The next local text edit uses the receipt revision and must succeed.
        execute(actor("other"), {**self.command_for(document, action="rename", nodeIds=["ref"], text="自己的记录"),
            "mapVersions": result["mapVersions"]})
        document.refresh_from_db()
        self.assertEqual(graph.index(document.document)["ref"]["text"], "自己的记录")

    def test_batch_reassignment_returns_the_same_authorized_document_contract(self):
        task, _ = self.assigned()
        document = self.receiver(task)
        result = self.edit(task, bulk=True)
        document.refresh_from_db()
        self.assertEqual(result["updatedTaskIds"], [str(task.pk)])
        self.assertEqual(result["unavailableTaskIds"], [str(task.pk)])
        self.assertEqual(result["mapVersions"], {str(document.pk): document.revision})
        self.assertEqual(graph.index(result["taskMapDocuments"][0]["document"])["ref"]["type"], "text")
        self.assertEqual(result["tasks"], [])
        self.assertNotIn("机密正文", json.dumps(result, ensure_ascii=False))

    def test_sender_cannot_receive_former_recipients_private_document_or_revision(self):
        for bulk in (False, True):
            with self.subTest(bulk=bulk):
                task, _ = self.assigned()
                document = self.receiver(task)
                result = self.edit(task, user="me", bulk=bulk)
                document.refresh_from_db()
                self.assertEqual(graph.index(document.document)["ref"]["type"], "text")
                # Reassignment back to the creator now automatically accepts
                # and returns their own collection/daily placement receipts.
                self.assertTrue(result["taskMapDocuments"])
                self.assertEqual({row["ownerUserId"] for row in result["taskMapDocuments"]}, {"me"})
                self.assertEqual(set(result["mapVersions"]), {row["id"] for row in result["taskMapDocuments"]})
                self.assertNotIn(str(document.pk), json.dumps(result))

    def test_content_only_edit_does_not_fetch_unrelated_maps(self):
        task, _ = self.assigned()
        self.receiver(task)
        self.workspace.refresh_from_db()
        response = api.task_item(actor(method="patch", data={"version": task.version, "orgRevision": 1,
            "revision": self.workspace.revision, "content": "只改标题"}), task.pk)
        self.assertEqual(response.status_code, 200, response.content)
        result = json.loads(response.content)
        self.assertEqual(result["item"]["content"], "只改标题")
        self.assertNotIn("taskMapDocuments", result)

    def test_supervised_changed_map_matches_owner_readonly_get_and_never_actor_only_content(self):
        from .task_document_views import document_item
        task, _ = self.assigned()
        document = self.receiver(task)
        private = execute(actor("other"), self.command_for(document, action="create", type="task",
            task={"content": "旧负责人自己的私人事项", "assigneeUserIds": ["other"]}))
        secret, _ = self.task("只允许操作人看的内容")
        document.refresh_from_db()
        document.document = graph.insert(document.document, [{"id": "stale-secret", "parentId": "",
            "type": "reference", "taskId": str(secret.pk)}], target_id="root")
        document.task_ids = graph.task_ids(document.document)
        document.save(update_fields=["document", "task_ids"])
        with patch("task_management_api.task_views._personal_work_people",
                return_value=[{"userId": "me"}, {"userId": "other"}]):
            result = self.edit(task, user="me")
            request = actor()
            request.method = "GET"
            response = document_item(request, document.pk)
        self.assertEqual(response.status_code, 200, response.content)
        expected = json.loads(response.content)["item"]
        supervised = [row for row in result["taskMapDocuments"] if row["id"] == str(document.pk)]
        self.assertEqual(supervised, [expected])
        self.assertEqual({row["id"] for row in expected["tasks"]}, {private["taskId"]})
        self.assertNotIn("只允许操作人看的内容", json.dumps(supervised, ensure_ascii=False))
        self.assertTrue(all(row["ownerUserId"] == "me" for row in result["taskMapDocuments"]
            if row["id"] != str(document.pk)))
        self.assertEqual({row["id"] for row in result["tasks"]}, {
            row["id"] for document in result["taskMapDocuments"] for row in document["tasks"]})
        self.assertFalse(expected["canManage"])
        self.assertTrue(all(not cap["canEditText"] and not cap["canMoveNode"]
            for cap in expected["nodeCapabilities"].values()))
        self.assertTrue(all(not row["canEditTask"] and not row["availableProcessActions"]
            for row in expected["tasks"]))
