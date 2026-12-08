"""Reassignments carry the same document context as ordinary mind-map edits."""
import json
import uuid

from django.test import TestCase
from django.utils import timezone

from . import task_views as api, test_task_deadline_workflow as fixture
from .models import TaskItem, TaskMindMapDocument, TaskMindMapOperation, TaskHistoryLog, TaskProcessRecord
from .task_permissions import can_edit_task
from .test_task_document_safety import DocumentFixture, actor


class TaskTransferContextTests(DocumentFixture, TestCase):
    incoming = fixture.TaskDeadlineWorkflowTests.incoming

    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()
        self.directory[1].extend({"userId": user, "name": user, "status": "active", "accountStatus": "enabled"}
            for user in ("admin", "next", "viewer"))

    def payload(self, task, **changes):
        self.workspace.refresh_from_db()
        return {"assigneeUserIds": ["next"], "assigneeUserId": "next", "assigneeDepartmentId": None,
            "version": task.version, "revision": str(self.workspace.revision), "orgRevision": 1,
            "documentStorageVersion": 1,
            "mapVersions": {str(row.pk): row.revision for row in TaskMindMapDocument.objects.all()},
            "taskVersions": {str(task.pk): task.version}, **changes}

    def request(self, task, payload, *, user="admin", admin=True, mode=True):
        request = actor(user, method="patch", path=f"/api/task-management/tasks/{task.pk}", data=payload)
        request._task_company_admin = admin
        if mode:
            request.META["HTTP_X_TASK_ADMINISTRATOR_MODE"] = "1"
        return request

    def snapshot(self):
        return {model.__name__: list(model.objects.order_by("pk").values()) for model in (
            TaskItem, TaskMindMapDocument, TaskMindMapOperation, TaskHistoryLog, TaskProcessRecord)}

    def assert_rejected(self, task, payload, code, status=403, **identity):
        before, revision = self.snapshot(), self.workspace.revision
        response = api.task_item(self.request(task, payload, **identity), task.pk)
        self.assertEqual(response.status_code, status, response.content)
        self.assertEqual(json.loads(response.content)["code"], code)
        self.assertEqual(self.snapshot(), before)
        self.workspace.refresh_from_db()
        self.assertEqual(self.workspace.revision, revision)

    def test_administrator_can_transfer_with_actual_mindmap_context(self):
        task = self.incoming(acceptance_state="accepted")
        before = (task.content, task.start_date, task.estimated_completion_date, task.version)
        request = self.request(task, self.payload(task))
        self.assertFalse(can_edit_task(request, task), "administrator has transfer rights, not content edit rights")
        response = api.task_item(request, task.pk)
        self.assertEqual(response.status_code, 200, response.content)
        task.refresh_from_db()
        self.assertEqual(task.assignee_user_id, "next")
        self.assertEqual(task.acceptance_state, "pending_acceptance")
        self.assertEqual((task.content, task.start_date, task.estimated_completion_date, task.version),
            (*before[:3], before[3] + 1))

    def test_legacy_and_partial_document_contexts_remain_compatible(self):
        for fields in ((), ("documentStorageVersion",), ("mapVersions",), ("taskVersions",)):
            with self.subTest(fields=fields):
                task = self.incoming()
                payload = self.payload(task)
                for key in {"documentStorageVersion", "mapVersions", "taskVersions"} - set(fields):
                    payload.pop(key)
                response = api.task_item(self.request(task, payload), task.pk)
                self.assertEqual(response.status_code, 200, response.content)
                task.refresh_from_db()
                self.assertEqual(task.assignee_user_id, "next")

    def test_sender_and_receiver_can_still_transfer(self):
        for user in ("other", "me"):
            with self.subTest(user=user):
                task = self.incoming(acceptance_state="accepted")
                response = api.task_item(self.request(task, self.payload(task), user=user, admin=False, mode=False), task.pk)
                self.assertEqual(response.status_code, 200, response.content)
                task.refresh_from_db()
                self.assertEqual(task.assignee_user_id, "next")
                self.assertEqual(task.acceptance_state, "pending_acceptance")

    def test_context_does_not_grant_transfer_to_unrelated_or_disabled_admin_mode(self):
        task = self.incoming()
        for identity in ({"mode": False}, {"user": "viewer", "admin": False},
                {"user": "viewer", "admin": False, "mode": False}):
            with self.subTest(identity=identity):
                self.assert_rejected(task, self.payload(task), "TASK_EDIT_FORBIDDEN", **identity)

    def test_transfer_capability_cannot_be_used_to_edit_other_fields(self):
        task = self.incoming()
        for changes in ({"content": "越权标题"}, {"detailHtml": "<p>越权详情</p>"},
                {"startDate": "2027-01-01"}, {"estimatedCompletionDate": "2027-02-01"},
                {"completionConfirmationRequired": False}, {"planningHorizon": "long"},
                {"recipients": []}, {"participantUserIds": []}, {"parentId": None}, {"unknownField": True}):
            with self.subTest(changes=changes):
                self.assert_rejected(task, self.payload(task, **changes), "TASK_EDIT_FORBIDDEN")

    def test_document_context_never_replaces_task_or_workspace_version(self):
        task = self.incoming()
        for changes, code in (({"version": None}, "TASK_VERSION_REQUIRED"),
                ({"version": task.version + 1}, "TASK_VERSION_CONFLICT"),
                ({"revision": None}, "WORKSPACE_REVISION_REQUIRED"),
                ({"revision": str(self.workspace.revision + 1)}, "REVISION_CONFLICT")):
            with self.subTest(changes=changes):
                self.assert_rejected(task, self.payload(task, **changes), code, status=409)

    def test_document_context_does_not_bypass_terminal_or_confirmation_rules(self):
        for stage in ("completed", "terminated"):
            task = self.incoming(workflow_stage=stage)
            with self.subTest(stage=stage):
                self.assert_rejected(task, self.payload(task), "TASK_EDIT_FORBIDDEN")
        task = self.incoming(workflow_stage="pending_confirmation", pending_action="complete")
        for user in ("other", "me"):
            with self.subTest(user=user):
                self.assert_rejected(task, self.payload(task), "TASK_TRANSFER_FORBIDDEN", user=user, admin=False, mode=False)

    def test_successful_transfer_receipt_replays_without_reassigning_again(self):
        task = self.incoming()
        payload = self.payload(task, operationId=str(uuid.uuid4()))
        response = api.task_item(self.request(task, payload), task.pk)
        self.assertEqual(response.status_code, 200, response.content)
        before = self.snapshot()
        replay = api.task_item(self.request(task, {**payload, "mapVersions": {}, "taskVersions": {}}), task.pk)
        self.assertEqual(replay.status_code, 200, replay.content)
        self.assertTrue(json.loads(replay.content)["replayed"])
        self.assertEqual(self.snapshot(), before)
