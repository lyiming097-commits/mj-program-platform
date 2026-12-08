"""A committed reassignment must remain recoverable after task access is lost."""
import json
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

from django.db import close_old_connections, connection, connections
from django.test import RequestFactory, TestCase, TransactionTestCase

from . import task_document as graph, task_views as api
from .models import TaskHistoryLog, TaskMindMapOperation
from .test_task_document_safety import DocumentFixture, actor
from . import test_task_acceptance_references as references


class TaskEditReceiptTests(DocumentFixture, TestCase):
    assigned = references.TaskAcceptanceReferenceTests.assigned
    receiver = references.TaskAcceptanceReferenceTests.receiver

    def payload(self, task, **values):
        self.workspace.refresh_from_db()
        return {"operationId": str(uuid.uuid4()), "revision": self.workspace.revision,
            "orgRevision": 1, "version": task.version, **values}

    def edit(self, task, payload, *, user="other"):
        return api.task_item(actor(user, method="patch", data=payload), task.pk)

    def recover(self, task, operation, *, user="other", acting=None):
        request = RequestFactory().get(f"/api/task-management/tasks/{task.pk}", {"operationId": operation})
        request.auth_user_id, request.auth_actor_user_id = user, acting or user
        request.auth_user_name = user
        request.auth_can_use_system_admin = request._task_company_admin = False
        return api.task_item(request, task.pk)

    def test_lost_reassignment_is_recovered_without_old_access_or_duplicate_history(self):
        task, _ = self.assigned()
        document = self.receiver(task)
        payload = self.payload(task, assigneeUserIds=["me"])
        first = self.edit(task, payload)
        self.assertEqual(first.status_code, 200, first.content)
        task.refresh_from_db()
        version, count = task.version, TaskHistoryLog.objects.count()
        for result in (self.edit(task, payload), self.recover(task, payload["operationId"])):
            self.assertEqual(result.status_code, 200, result.content)
            body = json.loads(result.content)
            self.assertEqual(body["taskMutationReceipt"], {"operationId": payload["operationId"],
                "taskId": str(task.pk), "version": version})
            self.assertIsNone(body["item"])
            self.assertEqual(body["unavailableTaskIds"], [str(task.pk)])
            self.assertEqual(graph.index(body["taskMapDocuments"][0]["document"])["ref"]["type"], "text")
            self.assertNotIn("机密正文", json.dumps(body, ensure_ascii=False))
        task.refresh_from_db()
        self.assertEqual(task.version, version)
        self.assertEqual(TaskHistoryLog.objects.count(), count)
        self.assertEqual(TaskMindMapOperation.objects.filter(operation_id=payload["operationId"]).count(), 1)

    def test_receipt_is_bound_to_business_payload_task_user_and_actor(self):
        task, _ = self.assigned()
        other, _ = self.task("另一个任务")
        payload = self.payload(task, content="新的标题")
        self.assertEqual(self.edit(task, payload, user="me").status_code, 200)
        for target, changes in ((task, {"content": "偷换"}), (other, {})):
            result = self.edit(target, {**payload, **changes}, user="me")
            self.assertEqual(result.status_code, 409, result.content)
            self.assertEqual(json.loads(result.content)["code"], "TASK_EDIT_OPERATION_REUSED")
        # Transport refresh does not change the identity of the business edit.
        self.assertEqual(self.edit(task, {**payload, "orgRevision": 100}, user="me").status_code, 200)
        for target, user, acting in ((task, "other", None), (task, "me", "administrator"), (other, "me", None)):
            result = self.recover(target, payload["operationId"], user=user, acting=acting)
            self.assertEqual(result.status_code, 404, result.content)
            self.assertEqual(json.loads(result.content)["code"], "TASK_MUTATION_NOT_FOUND")

    def test_no_receipt_is_not_success_and_invalid_ids_are_client_errors(self):
        task, _ = self.assigned()
        result = self.recover(task, str(uuid.uuid4()))
        self.assertEqual(result.status_code, 404)
        for value in ("bad", [], 123, ""):
            result = self.edit(task, self.payload(task, content="不保存", operationId=value))
            self.assertEqual(result.status_code, 400, result.content)
        task.refresh_from_db()
        self.assertEqual(task.content, "原来的标题")

    def test_receipt_failure_rolls_back_task_map_and_history(self):
        task, _ = self.assigned()
        document = self.receiver(task)
        before, version, count = document.document, task.version, TaskHistoryLog.objects.count()
        payload = self.payload(task, assigneeUserIds=["me"])
        with patch("task_management_api.task_edit_receipts.record", side_effect=RuntimeError("storage failed")):
            with self.assertRaises(RuntimeError):
                self.edit(task, payload)
        task.refresh_from_db()
        document.refresh_from_db()
        self.assertEqual((task.assignee_user_id, task.version), ("other", version))
        self.assertEqual(document.document, before)
        self.assertEqual(TaskHistoryLog.objects.count(), count)
        self.assertFalse(TaskMindMapOperation.objects.filter(operation_id=payload["operationId"]).exists())

    def test_recovery_projects_current_task_and_does_not_leak_former_receivers_map(self):
        task, _ = self.assigned()
        private = self.receiver(task)
        payload = self.payload(task, assigneeUserIds=["me"])
        self.assertEqual(self.edit(task, payload, user="me").status_code, 200)
        task.refresh_from_db()
        change = self.edit(task, self.payload(task, content="后来改的标题"), user="me")
        self.assertEqual(change.status_code, 200, change.content)
        result = self.recover(task, payload["operationId"], user="me")
        self.assertEqual(result.status_code, 200, result.content)
        body = json.loads(result.content)
        self.assertEqual(body["item"]["content"], "后来改的标题")
        self.assertNotIn(str(private.pk), json.dumps(body))
        self.assertEqual(result["Cache-Control"], "no-store")


@skipUnless(connection.vendor == "postgresql", "Receipt concurrency requires PostgreSQL row locks")
class TaskEditReceiptConcurrencyTests(DocumentFixture, TransactionTestCase):
    assigned = references.TaskAcceptanceReferenceTests.assigned
    receiver = references.TaskAcceptanceReferenceTests.receiver

    def test_simultaneous_identical_reassignment_has_one_commit_and_two_safe_receipts(self):
        task, _ = self.assigned()
        self.receiver(task)
        self.workspace.refresh_from_db()
        payload = {"operationId": str(uuid.uuid4()), "revision": self.workspace.revision,
            "orgRevision": 1, "version": task.version, "assigneeUserIds": ["me"]}
        before = TaskHistoryLog.objects.count()
        barrier = Barrier(2)

        def edit(_):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                response = api.task_item(actor("other", method="patch", data=payload), task.pk)
                return response.status_code, json.loads(response.content)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(edit, range(2)))
        self.assertEqual([status for status, _ in results], [200, 200], results)
        task.refresh_from_db()
        self.assertEqual(task.version, payload["version"] + 1)
        self.assertEqual(TaskHistoryLog.objects.count(), before + 1)
        self.assertEqual(TaskMindMapOperation.objects.filter(operation_id=payload["operationId"]).count(), 1)
        for _, result in results:
            self.assertIsNone(result["item"])
            self.assertEqual(result["unavailableTaskIds"], [str(task.pk)])
            self.assertEqual(result["taskMutationReceipt"]["operationId"], payload["operationId"])
            self.assertNotIn("机密正文", json.dumps(result, ensure_ascii=False))
