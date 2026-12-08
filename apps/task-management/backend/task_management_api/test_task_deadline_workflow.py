"""Atomic acceptance, independent deadline approvals and scoped interventions."""
from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
import json
from threading import Barrier
import uuid
from urllib.parse import urlsplit
from unittest import skipUnless
from unittest.mock import patch

from django.db import close_old_connections, connection, connections
from django.test import TestCase, TransactionTestCase
from django.http import QueryDict
from django.utils import timezone

from . import task_document as graph, task_views as api
from .models import (TaskDeadlineExtension, TaskDepartment, TaskDepartmentTreePermission, TaskDepartmentUsageScope,
    TaskHistoryLog, TaskItem, TaskLeaderIntervention, TaskMindMapDocument, TaskMindMapOperation, TaskProcessRecord)
from .task_permissions import can_view_task
from .task_document_daily import day_document, ensure_current
from .test_task_document_safety import DocumentFixture, actor


class TaskDeadlineWorkflowTests(DocumentFixture, TestCase):
    @staticmethod
    def get_request(user="me", path="/api/task-management/tasks"):
        request = actor(user)
        request.method, request.path = "GET", path
        request.GET = QueryDict(urlsplit(path).query)
        return request

    def setUp(self):
        super().setUp()
        self.directory[1].append({"userId": "leader", "name": "主管", "status": "active", "accountStatus": "enabled"})
        self.today = timezone.localdate()

    def incoming(self, **changes):
        values = dict(content="延期与介入任务", created_by_user_id="other", created_by_name="发起人",
            origin_scope="person", origin_user_id="other", source_scope="person", source_user_id="other",
            assignee_user_id="me", assignee_user_name="负责人", start_date=self.today,
            estimated_completion_date=self.today + timedelta(days=10))
        values.update(changes)
        task = TaskItem.objects.create(**values)
        source = TaskMindMapDocument.objects.create(key=f"deadline-source:{task.pk}", scope="person", kind="collection",
            owner_user_id="other", task_ids=[str(task.pk)], document=graph.insert(graph.new_document(), [
                {"id": "original", "parentId": "", "type": "task", "taskId": str(task.pk)}], target_id="root"))
        TaskItem.objects.filter(pk=task.pk).update(original_document=source, original_document_node_id="original")
        task.refresh_from_db()
        return task

    def command(self, task, action, **values):
        self.workspace.refresh_from_db()
        return {"action": action, "operationId": str(uuid.uuid4()), "version": task.version,
            "revision": str(self.workspace.revision), "orgRevision": 1, "expectedWorkflowStage": task.workflow_stage, **values}

    def process(self, task, action=None, *, user="me", payload=None, **values):
        payload = payload if payload is not None else self.command(task, action, **values)
        response = api.task_process_records(actor(user, path=f"/api/task-management/tasks/{task.pk}/process-records", data=payload), task.pk)
        return response.status_code, json.loads(response.content)

    def accept(self, task, **values):
        status, body = self.process(task, "accepted", expectedCompletionDate=(self.today + timedelta(days=10)).isoformat(), **values)
        self.assertEqual(status, 201, body)
        task.refresh_from_db()
        return body

    def test_late_accept_immediately_places_and_accepts_without_changing_requirement(self):
        task = self.incoming(start_date=self.today + timedelta(days=2))
        required = task.estimated_completion_date
        promised = required + timedelta(days=5)
        status, body = self.process(task, "accepted", expectedCompletionDate=promised.isoformat(),
            contentHtml="<p>材料交付延后，需要五天调整</p>")
        self.assertEqual(status, 201, body)
        task.refresh_from_db()
        self.assertEqual(task.acceptance_state, "accepted")
        self.assertEqual(task.estimated_completion_date, required)
        self.assertEqual(task.promised_completion_date, promised)
        self.assertEqual(body["item"]["workflowState"], "not_started")
        self.assertEqual(body["item"]["requiredCompletionDate"], required.isoformat())
        self.assertEqual(body["item"]["deadlineExtension"]["pending"]["requestedCompletionDate"], promised.isoformat())
        document = TaskMindMapDocument.objects.get(pk=body["placement"]["mapId"])
        self.assertEqual((document.kind, document.effective_date, document.owner_user_id), ("daily", self.today, "me"))
        self.assertEqual(document.document["nodes"][-1]["type"], "reference")
        self.assertEqual(body["placement"]["mapContext"]["effectiveDate"], self.today.isoformat())
        start = day_document("me", task.start_date)
        self.assertEqual(start.document["nodes"][-1]["taskId"], str(task.pk))
        self.map.refresh_from_db()
        self.assertEqual(body["placement"]["mapVersions"], {str(row.pk): row.revision for row in (self.map, document, start)})
        self.assertTrue(body["placement"]["changed"])
        self.assertEqual({row["id"] for row in body["taskMapDocuments"]}, {str(self.map.pk), str(document.pk), str(start.pk)})
        self.assertEqual(self.map.document["nodes"][-1]["type"], "reference")
        self.assertEqual(self.map.document["nodes"][-1]["taskId"], str(task.pk))
        self.assertTrue(body["reloadWorkspace"])
        self.assertEqual(task.process_records.count(), 2)

    def test_late_acceptance_requires_text_without_partial_task_or_position_writes(self):
        task = self.incoming(start_date=self.today + timedelta(days=2))
        before = TaskItem.objects.values().get(pk=task.pk)
        documents = list(TaskMindMapDocument.objects.order_by("pk").values())
        original_revision = self.workspace.revision
        expected_date = (task.estimated_completion_date + timedelta(days=1)).isoformat()
        for content in ({}, {"contentHtml": None}, {"contentHtml": ""},
                {"contentHtml": "<p> &nbsp; <br>\t</p>"},
                {"contentHtml": "<script>只有脚本内容</script>"},
                {"contentHtml": '<img src="data:image/png;base64,aGVsbG8=" alt="图片不能代替说明">'}):
            with self.subTest(content=content):
                status, body = self.process(task, "accepted", expectedCompletionDate=expected_date, **content)
                self.assertEqual(status, 400, body)
                self.assertEqual(body["code"], "INVALID_PROCESS_CONTENT")
                self.assertIn("延期申请说明", body["error"])
                self.assertEqual(TaskItem.objects.values().get(pk=task.pk), before)
                self.assertEqual(list(TaskMindMapDocument.objects.order_by("pk").values()), documents)
                self.workspace.refresh_from_db()
                self.assertEqual(self.workspace.revision, original_revision)
                self.assertFalse(TaskProcessRecord.objects.exists())
                self.assertFalse(TaskDeadlineExtension.objects.exists())
                self.assertFalse(TaskMindMapOperation.objects.exists())
                self.assertFalse(TaskHistoryLog.objects.exists())

    def test_on_time_acceptance_does_not_require_extension_reason(self):
        for offset in (-1, 0):
            with self.subTest(offset=offset):
                task = self.incoming()
                proposed = task.estimated_completion_date + timedelta(days=offset)
                status, body = self.process(task, "accepted", expectedCompletionDate=proposed.isoformat())
                self.assertEqual(status, 201, body)
                task.refresh_from_db()
                self.assertEqual(task.acceptance_state, "accepted")
                self.assertIsNone(task.pending_deadline_extension_id)
                self.assertEqual(task.promised_completion_date, proposed)

    def test_accept_reuses_existing_position_and_is_idempotent(self):
        task = self.incoming()
        document = day_document("me", self.today)
        document.document = graph.insert(document.document, [{"id": "present", "parentId": "", "type": "reference", "taskId": str(task.pk)}], target_id="root")
        document.task_ids = [str(task.pk)]
        document.save()
        payload = self.command(task, "accepted", expectedCompletionDate=task.estimated_completion_date.isoformat())
        status, first = self.process(task, payload=payload)
        self.assertEqual(status, 201, first)
        status, replay = self.process(task, payload=payload)
        self.assertEqual(status, 200, replay)
        self.assertTrue(replay["replayed"])
        self.assertEqual(first["placement"]["nodeIds"], ["present"])
        self.assertEqual(TaskMindMapDocument.objects.filter(kind="daily").count(), 1)
        self.assertEqual(task.process_records.filter(action="accepted").count(), 1)
        status, body = self.process(task, payload={**payload, "expectedCompletionDate": (self.today + timedelta(days=20)).isoformat()})
        self.assertEqual(status, 409, body)
        self.assertEqual(body["code"], "PROCESS_OPERATION_REUSED")

    def test_accept_requires_date_and_rejects_invalid_values_without_partial_positions(self):
        task = self.incoming()
        for values in ({}, {"expectedCompletionDate": ""}, {"expectedCompletionDate": "invalid"},
                {"expectedCompletionDate": (self.today - timedelta(days=1)).isoformat()}):
            status, body = self.process(task, "accepted", **values)
            self.assertEqual(status, 400, body)
            task.refresh_from_db()
            self.assertEqual(task.acceptance_state, "pending_acceptance")
            self.assertFalse(TaskMindMapDocument.objects.filter(kind="daily").exists())
            self.map.refresh_from_db()
            self.assertEqual(len(self.map.document["nodes"]), 1)
            self.assertFalse(task.process_records.exists())

    def test_legacy_storage_does_not_accept_into_an_invisible_document(self):
        task = self.incoming()
        self.workspace.document_storage_version = 0
        self.workspace.save(update_fields=["document_storage_version"])
        self.assertNotIn("accepted", api._available_task_process_actions(task, actor()))
        status, body = self.process(task, "accepted", expectedCompletionDate=task.estimated_completion_date.isoformat())
        self.assertEqual(status, 409, body)
        self.assertEqual(body["code"], "ACCEPTANCE_STORAGE_REQUIRED")
        task.refresh_from_db()
        self.assertEqual(task.acceptance_state, "pending_acceptance")
        self.assertFalse(TaskMindMapDocument.objects.filter(kind="daily").exists())
        self.assertFalse(task.process_records.exists())

    def test_accept_without_requirement_records_promise_without_inventing_requirement(self):
        task = self.incoming(estimated_completion_date=None)
        body = self.accept(task)
        self.assertIsNone(task.estimated_completion_date)
        self.assertEqual(task.promised_completion_date, self.today + timedelta(days=10))
        self.assertIsNone(task.pending_deadline_extension_id)
        self.assertEqual(body["item"]["workflowState"], "processing")

    def test_accept_without_start_creates_only_todays_position(self):
        task = self.incoming(start_date=None)
        result = self.accept(task)
        document = TaskMindMapDocument.objects.get(kind="daily", owner_user_id="me")
        self.assertEqual(document.effective_date, self.today)
        self.assertEqual(result["placement"]["nodeIds"], [document.document["nodes"][-1]["id"]])
        self.assertIsNone(task.start_date)

    def test_historical_start_position_survives_rollover(self):
        task = self.incoming(start_date=self.today - timedelta(days=7))
        result = self.accept(task)
        original_day = day_document("me", task.start_date)
        before = original_day.document
        ensure_current("me", today=self.today + timedelta(days=1))
        original_day.refresh_from_db()
        self.assertEqual(original_day.document, before)
        self.assertEqual(original_day.document["nodes"][-1]["taskId"], str(task.pk))
        self.assertEqual(result["placement"]["mapContext"]["effectiveDate"], self.today.isoformat())
        next_day = day_document("me", self.today + timedelta(days=1))
        self.assertEqual(next_day.task_ids, [str(task.pk)])

    def test_existing_historical_start_keeps_its_identity_and_parent(self):
        task = self.incoming(start_date=self.today - timedelta(days=7))
        original_day = day_document("me", task.start_date)
        original_day.document = graph.insert(original_day.document, [
            {"id": "folder", "parentId": "", "type": "text", "text": "原来的计划"},
            {"id": "reference", "parentId": "folder", "type": "reference", "taskId": str(task.pk)},
        ], target_id="root")
        original_day.task_ids = [str(task.pk)]
        original_day.save()
        self.accept(task)
        ensure_current("me", today=self.today + timedelta(days=1))
        original_day.refresh_from_db()
        self.assertEqual([row["id"] for row in original_day.document["nodes"]], ["root", "folder", "reference"])
        self.assertEqual(original_day.document["nodes"][-1]["parentId"], "folder")

    def test_rollover_to_scheduled_start_reuses_that_position(self):
        task = self.incoming(start_date=self.today + timedelta(days=2))
        self.accept(task)
        start = day_document("me", task.start_date)
        before = start.document
        ensure_current("me", today=task.start_date)
        start.refresh_from_db()
        self.assertEqual(start.document, before)
        self.assertEqual(start.task_ids, [str(task.pk)])
        ensure_current("me", today=task.start_date + timedelta(days=1))
        next_day = day_document("me", task.start_date + timedelta(days=1))
        self.assertEqual(next_day.task_ids, [str(task.pk)])

    def test_only_receiver_can_accept_and_stale_version_does_not_create_position(self):
        task = self.incoming()
        for user in ("other", "leader"):
            status, body = self.process(task, "accepted", user=user, expectedCompletionDate=task.estimated_completion_date.isoformat())
            self.assertIn(status, (403, 404), body)
        payload = self.command(task, "accepted", expectedCompletionDate=task.estimated_completion_date.isoformat())
        TaskItem.objects.filter(pk=task.pk).update(version=2)
        status, body = self.process(task, payload=payload)
        self.assertEqual(status, 409, body)
        self.assertFalse(TaskMindMapDocument.objects.filter(kind="daily").exists())

    def test_approval_changes_requirement_only_when_initiator_approves(self):
        task = self.incoming()
        self.accept(task)
        required = task.estimated_completion_date
        promised = required + timedelta(days=5)
        status, body = self.process(task, "extension_requested", requestedCompletionDate=promised.isoformat())
        self.assertEqual(status, 201, body)
        task.refresh_from_db()
        request_id = str(task.pending_deadline_extension_id)
        self.assertEqual(task.estimated_completion_date, required)
        status, body = self.process(task, "extension_approved", expectedExtensionId=request_id)
        self.assertEqual(status, 403, body)
        status, body = self.process(task, "extension_approved", user="other", expectedExtensionId=request_id)
        self.assertEqual(status, 201, body)
        task.refresh_from_db()
        self.assertEqual(task.estimated_completion_date, promised)
        self.assertIsNone(task.pending_deadline_extension_id)
        self.assertEqual(task.workflow_stage, "processing")

    def test_rejection_keeps_both_dates_and_allows_a_new_request(self):
        task = self.incoming()
        promised = task.estimated_completion_date + timedelta(days=3)
        status, body = self.process(task, "extension_requested", requestedCompletionDate=promised.isoformat())
        self.assertEqual(status, 201, body)
        task.refresh_from_db()
        extension = task.pending_deadline_extension_id
        status, body = self.process(task, "extension_rejected", user="other", expectedExtensionId=str(extension), contentHtml="<p>请按原时间完成</p>")
        self.assertEqual(status, 201, body)
        task.refresh_from_db()
        self.assertEqual(task.promised_completion_date, promised)
        self.assertEqual(task.estimated_completion_date, self.today + timedelta(days=10))
        self.assertIsNone(task.pending_deadline_extension_id)
        status, body = self.process(task, "extension_requested", requestedCompletionDate=(promised + timedelta(days=1)).isoformat())
        self.assertEqual(status, 201, body)
        self.assertEqual(TaskDeadlineExtension.objects.filter(task=task).count(), 2)

    def test_pending_confirmation_rejects_new_extension_without_changing_stage(self):
        task = self.incoming(workflow_stage="pending_confirmation", pending_action="complete")
        status, body = self.process(task, "extension_requested", requestedCompletionDate=(self.today + timedelta(days=20)).isoformat())
        self.assertEqual(status, 403, body)
        task.refresh_from_db()
        self.assertIsNone(task.pending_deadline_extension_id)
        self.assertEqual((task.workflow_stage, task.ended_at), ("pending_confirmation", None))

    def test_terminal_tasks_offer_restart_and_registration_but_reject_new_requests_without_writes(self):
        from .task_deadline_workflow import metadata
        for stage in ("completed", "terminated"):
            with self.subTest(stage=stage):
                task = self.incoming(workflow_stage=stage)
                before = TaskItem.objects.values().get(pk=task.pk)
                for user in ("me", "other"):
                    self.assertEqual(api._available_task_process_actions(task, actor(user)), ["restarted", "task_archived", "progress"])
                    details = metadata(task, actor(user))
                    self.assertFalse(details["deadlineExtension"]["canRequest"])
                    self.assertFalse(details["leaderIntervention"]["canRequest"])
                    for action, values in (("extension_requested", {
                            "requestedCompletionDate": (self.today + timedelta(days=20)).isoformat()}),
                            ("intervention_requested", {"interventionUserId": "leader", "contentHtml": "<p>请协调</p>"})):
                        status, body = self.process(task, action, user=user, **values)
                        self.assertEqual((status, body["code"]), (403, "PROCESS_ACTION_FORBIDDEN"), body)
                self.assertEqual(TaskItem.objects.values().get(pk=task.pk), before)
                self.assertFalse(task.deadline_extensions.exists())
                self.assertFalse(task.leader_interventions.exists())
                self.assertFalse(task.process_records.exists())
                self.assertFalse(TaskMindMapOperation.objects.exists())

    def test_terminal_pending_requests_remain_history_without_processing_or_dashboard_entries(self):
        from .task_dashboard import task_dashboard
        from .task_deadline_workflow import metadata
        for stage in ("completed", "terminated"):
            with self.subTest(stage=stage):
                task = self.incoming()
                self.process(task, "extension_requested", requestedCompletionDate=(self.today + timedelta(days=20)).isoformat())
                task.refresh_from_db()
                self.process(task, "intervention_requested", interventionUserId="leader", contentHtml="<p>请协调</p>")
                task.refresh_from_db()
                task.workflow_stage = stage
                task.save(update_fields=["workflow_stage"])
                task.refresh_from_db()
                before = TaskItem.objects.values().get(pk=task.pk)
                extension = TaskDeadlineExtension.objects.values().get(task=task)
                intervention = TaskLeaderIntervention.objects.values().get(task=task)
                records = list(task.process_records.values())
                receipt_count = TaskMindMapOperation.objects.count()
                for user in ("me", "other", "leader"):
                    details = metadata(task, actor(user))
                    self.assertFalse(details["deadlineExtension"]["canApprove"])
                    self.assertFalse(details["deadlineExtension"]["canReject"])
                    self.assertFalse(details["leaderIntervention"]["canResolve"])
                    self.assertIsNotNone(details["deadlineExtension"]["pending"])
                    self.assertIsNotNone(details["leaderIntervention"]["pending"])
                    response = task_dashboard(self.get_request(user, path="/api/task-management/dashboard?section=confirmation"))
                    self.assertEqual(response.status_code, 200, response.content)
                    self.assertEqual(json.loads(response.content)["dashboard"]["counts"]["confirmation"], 0)
                self.assertFalse(can_view_task(actor("leader"), task, self.workspace))
                for action in ("extension_approved", "extension_rejected"):
                    status, body = self.process(task, action, user="other",
                        expectedExtensionId=str(task.pending_deadline_extension_id), contentHtml="<p>处理延期</p>")
                    self.assertEqual((status, body["code"]), (403, "PROCESS_ACTION_FORBIDDEN"), body)
                for action in ("intervention_continued", "intervention_abandoned"):
                    status, body = self.process(task, action, user="leader",
                        expectedInterventionId=str(task.pending_leader_intervention_id), contentHtml="<p>处理介入</p>")
                    self.assertEqual((status, body["code"]), (404, "TASK_NOT_FOUND"), body)
                self.assertEqual(TaskItem.objects.values().get(pk=task.pk), before)
                self.assertEqual(TaskDeadlineExtension.objects.values().get(task=task), extension)
                self.assertEqual(TaskLeaderIntervention.objects.values().get(task=task), intervention)
                self.assertEqual(list(task.process_records.values()), records)
                self.assertEqual(TaskMindMapOperation.objects.count(), receipt_count)

    def test_changed_requirement_rejects_stale_approval_but_can_reject_request(self):
        task = self.incoming()
        self.process(task, "extension_requested", requestedCompletionDate=(self.today + timedelta(days=20)).isoformat())
        task.refresh_from_db()
        task.estimated_completion_date = self.today + timedelta(days=12)
        task.save(update_fields=["estimated_completion_date"])
        from .task_deadline_workflow import metadata
        actions = api._available_task_process_actions(task, actor("other"))
        self.assertNotIn("extension_approved", actions)
        self.assertIn("extension_rejected", actions)
        self.assertFalse(metadata(task, actor("other"))["deadlineExtension"]["canApprove"])
        status, body = self.process(task, "extension_approved", user="other", expectedExtensionId=str(task.pending_deadline_extension_id))
        self.assertEqual(status, 409, body)
        self.assertEqual(body["code"], "EXTENSION_DEADLINE_CHANGED")
        status, body = self.process(task, "extension_rejected", user="other", expectedExtensionId=str(task.pending_deadline_extension_id), contentHtml="<p>要求已调整</p>")
        self.assertEqual(status, 201, body)

    def test_terminal_extension_does_not_change_historical_actual_completion_date(self):
        task = self.incoming(workflow_stage="completed", ended_at=None)
        finished = timezone.now() - timedelta(days=3)
        record = TaskProcessRecord.objects.create(task=task, action="completed",
            from_stage="processing", to_stage="completed", task_version=task.version)
        TaskProcessRecord.objects.filter(pk=record.pk).update(created_at=finished)
        TaskItem.objects.filter(pk=task.pk).update(ended_at=None)
        task.refresh_from_db()
        status, body = self.process(task, "extension_requested",
            requestedCompletionDate=(self.today + timedelta(days=20)).isoformat())
        self.assertEqual(status, 403, body)
        expected = timezone.localtime(finished).date().isoformat()
        response = api.task_item(self.get_request(), task.pk)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(json.loads(response.content)["item"]["timelineEndDate"], expected)
        task.refresh_from_db()
        self.assertIsNone(task.pending_deadline_extension_id)
        self.assertIsNone(task.ended_at)

    def test_accept_replaces_extension_if_initiator_changed_requirement(self):
        task = self.incoming()
        promised = self.today + timedelta(days=20)
        status, body = self.process(task, "extension_requested", requestedCompletionDate=promised.isoformat())
        self.assertEqual(status, 201, body)
        task.refresh_from_db()
        previous = task.pending_deadline_extension_id
        task.estimated_completion_date = self.today + timedelta(days=12)
        task.save(update_fields=["estimated_completion_date"])
        status, body = self.process(task, "accepted", expectedCompletionDate=promised.isoformat(),
            contentHtml="<p>材料交付仍需等待，请按新的预计日期处理</p>")
        self.assertEqual(status, 201, body)
        task.refresh_from_db()
        self.assertNotEqual(task.pending_deadline_extension_id, previous)
        self.assertEqual(TaskDeadlineExtension.objects.get(pk=previous).status, "cancelled")
        status, body = self.process(task, "extension_approved", user="other",
            expectedExtensionId=str(task.pending_deadline_extension_id))
        self.assertEqual(status, 201, body)

    def test_restart_preserves_dates_and_pending_extension_for_both_parties(self):
        for user in ("me", "other"):
            with self.subTest(user=user):
                start = self.today - timedelta(days=20)
                due = self.today - timedelta(days=10)
                promised = self.today + timedelta(days=5)
                task = self.incoming(start_date=start, estimated_completion_date=due,
                    acceptance_state="accepted")
                status, body = self.process(task, "extension_requested", requestedCompletionDate=promised.isoformat())
                self.assertEqual(status, 201, body)
                task.refresh_from_db()
                extension_id = str(task.pending_deadline_extension_id)
                task.workflow_stage = "completed"
                task.save(update_fields=["workflow_stage"])
                status, body = self.process(task, "restarted", user=user)
                self.assertEqual(status, 201, body)
                task.refresh_from_db()
                self.assertEqual((task.start_date, task.estimated_completion_date,
                    task.promised_completion_date), (start, due, promised))
                self.assertEqual(str(task.pending_deadline_extension_id), extension_id)
                self.assertEqual(task.workflow_stage, "processing")
                self.assertEqual(task.timeline_history[-1]["estimatedCompletionDate"], due.isoformat())
                self.assertEqual(task.timeline_history[-1]["supersededDate"], self.today.isoformat())
                status, body = self.process(task, "extension_approved", user="other", expectedExtensionId=extension_id)
                self.assertEqual(status, 201, body)
                task.refresh_from_db()
                self.assertEqual(task.estimated_completion_date, promised)

    def test_receiver_cannot_patch_required_date_or_clear_it_via_start(self):
        task = self.incoming()
        for values in ({"estimatedCompletionDate": (self.today + timedelta(days=20)).isoformat()},
                {"startDate": (self.today + timedelta(days=20)).isoformat()}):
            response = api.task_item(actor(data={"version": task.version, "revision": self.workspace.revision, "orgRevision": 1, **values}, method="patch"), task.pk)
            self.assertEqual(response.status_code, 403, response.content)
            task.refresh_from_db()
            self.assertEqual(task.estimated_completion_date, self.today + timedelta(days=10))
        response = api.task_item(actor(data={"version": task.version, "revision": self.workspace.revision, "orgRevision": 1,
            "estimatedCompletionDate": task.estimated_completion_date.isoformat(), "content": "可以改标题"}, method="patch"), task.pk)
        self.assertEqual(response.status_code, 200, response.content)

    def test_reassignment_cancels_both_pending_requests_and_clears_promise(self):
        task = self.incoming()
        self.process(task, "extension_requested", requestedCompletionDate=(self.today + timedelta(days=20)).isoformat())
        task.refresh_from_db()
        self.process(task, "intervention_requested", interventionUserId="leader", contentHtml="<p>请协助</p>")
        task.refresh_from_db()
        task.assignee_user_id = "leader"
        task.save(update_fields=["assignee_user_id"])
        task.refresh_from_db()
        self.assertIsNone(task.promised_completion_date)
        self.assertIsNone(task.pending_deadline_extension_id)
        self.assertIsNone(task.pending_leader_intervention_id)
        self.assertEqual(task.deadline_extensions.get().status, "cancelled")
        self.assertEqual(task.leader_interventions.get().status, "cancelled")

    def test_intervention_grants_only_read_and_decision_until_resolved(self):
        task = self.incoming()
        self.assertFalse(can_view_task(actor("leader"), task, self.workspace))
        status, body = self.process(task, "intervention_requested", interventionUserId="leader", contentHtml="<p>需要协调资源</p>")
        self.assertEqual(status, 201, body)
        task.refresh_from_db()
        self.assertEqual(task.workflow_stage, "processing")
        self.assertTrue(can_view_task(actor("leader"), task, self.workspace))
        details = api.task_item(self.get_request("leader"), task.pk)
        self.assertEqual(details.status_code, 200, details.content)
        item = json.loads(details.content)["item"]
        self.assertFalse(item["canEdit"])
        self.assertIn("intervention_continued", item["availableProcessActions"])
        self.assertEqual(item["workflowState"], "leader_intervention")
        self.assertEqual(item["workflowStage"], "processing")
        self.workspace.refresh_from_db()
        response = api.task_item(actor("leader", method="patch", data={"version": task.version, "revision": self.workspace.revision, "orgRevision": 1, "content": "非法修改"}), task.pk)
        self.assertEqual(response.status_code, 403, response.content)
        response = api.task_process_records(self.get_request("leader"), task.pk)
        self.assertEqual(response.status_code, 200, response.content)
        status, body = self.process(task, "intervention_continued", user="leader", expectedInterventionId=str(task.pending_leader_intervention_id), contentHtml="<p>已经协调，请继续</p>")
        self.assertEqual(status, 201, body)
        task.refresh_from_db()
        self.assertEqual(task.workflow_stage, "processing")
        self.assertTrue(can_view_task(actor("leader"), task, self.workspace))
        self.assertEqual(body["item"]["availableProcessActions"], ["progress", "withdrawn"])
        self.process(task, "completed_directly", user="other")
        task.refresh_from_db()
        self.assertFalse(can_view_task(actor("leader"), task, self.workspace))

    def test_intervention_display_overlay_preserves_and_restores_underlying_state(self):
        cases = (("processing", "pending_acceptance", self.today, "pending_acceptance", ""),
            ("processing", "accepted", None, "not_started", ""),
            ("processing", "accepted", self.today + timedelta(days=2), "not_started", ""),
            ("processing", "accepted", self.today, "processing", ""),
            ("pending_confirmation", "accepted", self.today, "pending_confirmation", "complete"),
            ("pending_confirmation", "accepted", self.today, "pending_confirmation", "terminate"))
        for stage, acceptance, start, expected, pending_action in cases:
            with self.subTest(stage=stage, acceptance=acceptance, start=start, pending_action=pending_action):
                task = self.incoming(workflow_stage=stage, start_date=start, pending_action=pending_action)
                TaskItem.objects.filter(pk=task.pk).update(acceptance_state=acceptance)
                task.refresh_from_db()
                self.assertEqual(api._task_workflow_state(task), expected)
                requester = "other" if stage == "pending_confirmation" else "me"
                status, body = self.process(task, "intervention_requested", user=requester, interventionUserId="leader", contentHtml="<p>请协调资源</p>")
                self.assertEqual(status, 201, body)
                task.refresh_from_db()
                self.assertEqual((task.workflow_stage, task.pending_action), (stage, pending_action))
                self.assertEqual(body["item"]["workflowState"], "leader_intervention")
                self.assertEqual(body["item"]["workflowStateLabel"], "领导介入")
                self.assertEqual(body["item"]["leaderIntervention"]["pending"]["status"], "pending")
                self.assertEqual((body["record"]["fromState"], body["record"]["toState"]), (expected, "leader_intervention"))
                self.assertEqual(body["record"]["toStateLabel"], "领导介入")
                actions = api._available_task_process_actions(task, actor())
                self.assertEqual(set(actions), {"progress", "withdrawn"} if requester == "me" else {"progress"})
                self.assertNotIn("intervention_requested", actions)
                response = api.task_item(self.get_request("other"), task.pk)
                self.assertEqual(json.loads(response.content)["item"]["workflowState"], "leader_intervention")
                status, body = self.process(task, "intervention_continued", user="leader",
                    expectedInterventionId=str(task.pending_leader_intervention_id), contentHtml="<p>已协调，请继续</p>")
                self.assertEqual(status, 201, body)
                task.refresh_from_db()
                resumed = "not_started" if start is None or start > self.today else "processing"
                self.assertEqual(api._task_workflow_state(task), resumed)
                self.assertEqual((task.workflow_stage, task.pending_action), ("processing", ""))
                record = task.process_records.get(action="intervention_continued")
                self.assertEqual((record.from_stage, record.to_stage), ("leader_intervention", resumed))
                record.full_clean()

    def test_intervention_name_survives_workspace_summary_and_clears_after_decision(self):
        task = self.incoming()
        self.accept(task)
        status, body = self.process(task, "intervention_requested", interventionUserId="leader",
            contentHtml="<p>请协调资源</p>")
        self.assertEqual(status, 201, body)
        task.refresh_from_db()
        response = api.workspace(self.get_request(path="/api/task-management/workspace?view=personal_work"))
        self.assertEqual(response.status_code, 200, response.content)
        summary = next(row for row in json.loads(response.content)["tasks"] if row["id"] == str(task.pk))
        self.assertEqual(summary["workflowState"], "leader_intervention")
        self.assertEqual(summary["leaderInterventionName"], "主管")
        self.assertNotIn("leaderIntervention", summary, "summaries need no full request/reason metadata")
        self.assertEqual(body["item"]["leaderInterventionName"], summary["leaderInterventionName"])
        self.assertEqual(body["item"]["leaderIntervention"]["pending"]["interventionName"], "主管")
        redacted = api._serialize_task(task, actor(), self.workspace,
            direct_view_scopes=set(), ancestor_view_scopes={"personal"})
        self.assertEqual(redacted["leaderInterventionName"], "")
        status, body = self.process(task, "intervention_continued", user="leader",
            expectedInterventionId=str(task.pending_leader_intervention_id), contentHtml="<p>继续处理</p>")
        self.assertEqual(status, 201, body)
        self.assertEqual(body["item"]["leaderInterventionName"], "")
        response = api.workspace(self.get_request(path="/api/task-management/workspace?view=personal_work"))
        summary = next(row for row in json.loads(response.content)["tasks"] if row["id"] == str(task.pk))
        self.assertEqual(summary["leaderInterventionName"], "")
        self.assertEqual(summary["workflowState"], "processing")

    def test_intervention_history_tracks_progress_and_terminal_precedence(self):
        task = self.incoming()
        self.accept(task)
        self.process(task, "intervention_requested", interventionUserId="leader", contentHtml="<p>请协调</p>")
        task.refresh_from_db()
        status, body = self.process(task, "progress", contentHtml="<p>继续处理</p>")
        self.assertEqual(status, 201, body)
        self.assertEqual((body["record"]["fromState"], body["record"]["toState"]), ("leader_intervention", "leader_intervention"))
        task.refresh_from_db()
        status, body = self.process(task, "completed_directly", user="other")
        self.assertEqual(status, 201, body)
        task.refresh_from_db()
        self.assertEqual(body["item"]["workflowState"], "completed")
        self.assertEqual((body["record"]["fromState"], body["record"]["toState"]), ("leader_intervention", "completed"))
        self.assertEqual(api._available_task_process_actions(task, actor()), ["restarted", "task_archived", "progress"])

    def test_resolved_or_foreign_intervention_pointer_does_not_change_display_state(self):
        from .task_deadline_workflow import metadata
        task = self.incoming()
        self.process(task, "intervention_requested", interventionUserId="leader", contentHtml="<p>请协调</p>")
        task.refresh_from_db()
        intervention = task.pending_leader_intervention
        intervention.status = "continued"
        intervention.save(update_fields=["status"])
        task.refresh_from_db()
        self.assertEqual(api._task_workflow_state(task), "pending_acceptance")
        self.assertIsNone(metadata(task, actor())["leaderIntervention"]["pending"])
        another = self.incoming(pending_leader_intervention=intervention)
        self.assertEqual(api._task_workflow_state(another), "pending_acceptance")

    def test_abandon_decision_requires_initiator_confirmation(self):
        task = self.incoming()
        self.process(task, "intervention_requested", interventionUserId="leader", contentHtml="<p>请协调</p>")
        task.refresh_from_db()
        status, body = self.process(task, "intervention_abandoned", user="leader", expectedInterventionId=str(task.pending_leader_intervention_id), contentHtml="<p>建议放弃</p>")
        self.assertEqual(status, 201, body)
        task.refresh_from_db()
        self.assertEqual(task.workflow_stage, "pending_confirmation")
        self.assertEqual(task.pending_action, "terminate")
        self.assertIsNotNone(task.pending_abandon_record_id)

    def test_dashboard_separates_extension_review_from_leader_confirmation(self):
        from .task_dashboard import task_dashboard
        task = self.incoming()
        self.process(task, "extension_requested", requestedCompletionDate=(self.today + timedelta(days=20)).isoformat())
        task.refresh_from_db()
        self.process(task, "intervention_requested", interventionUserId="leader", contentHtml="<p>请协调</p>")
        for user, section in (("other", "extension"), ("leader", "confirmation")):
            request = self.get_request(user, path=f"/api/task-management/dashboard?section={section}")
            response = task_dashboard(request)
            self.assertEqual(response.status_code, 200, response.content)
            body = json.loads(response.content)["dashboard"]
            self.assertEqual(body["counts"][section], 1)
            self.assertEqual(body["counts"]["confirmation" if section == "extension" else "extension"], 0)
            self.assertEqual(body["items"][0]["task"]["id"], str(task.pk))

    def test_dashboard_extension_scope_counts_search_and_resolved_requests(self):
        from .task_dashboard import task_dashboard

        def read(user="other", section="extension", query=""):
            response = task_dashboard(self.get_request(user, path=f"/api/task-management/dashboard?section={section}{query}"))
            self.assertEqual(response.status_code, 200, response.content)
            return json.loads(response.content)["dashboard"]

        for decision in ("extension_approved", "extension_rejected", "extension_withdrawn"):
            with self.subTest(decision=decision):
                task = self.incoming(content=f"审核延期-{decision}")
                original_date = task.estimated_completion_date
                requested_date = original_date + timedelta(days=5)
                status, body = self.process(task, "extension_requested", requestedCompletionDate=requested_date.isoformat())
                self.assertEqual(status, 201, body)
                task.refresh_from_db()
                data = read()
                self.assertEqual(data["counts"]["extension"], 1)
                self.assertEqual(data["counts"]["confirmation"], 0)
                self.assertEqual(data["moduleCounts"]["todo"], 1)
                self.assertEqual([row["task"]["id"] for row in data["items"]], [str(task.pk)])
                self.assertEqual(len(read(section="todo")["items"]), 1)
                pending = data["items"][0]["task"]["deadlineExtension"]["pending"]
                self.assertEqual(pending["requestedCompletionDate"], requested_date.isoformat())
                self.assertEqual(pending["originalCompletionDate"], original_date.isoformat())
                self.assertEqual(read(query="&search=does-not-match")["total"], 0)
                self.assertEqual(read(query="&search=does-not-match")["counts"]["extension"], 1)
                self.assertEqual(read("me")["total"], 0, "applicant is not the approver")
                self.assertEqual(read("leader")["total"], 0, "unrelated user cannot read private requests")
                # Date changes can disable approval, but rejection still needs an inbox entry.
                TaskItem.objects.filter(pk=task.pk).update(estimated_completion_date=original_date + timedelta(days=1))
                self.assertEqual(read()["total"], 1)
                self.assertNotIn("extension_approved", read()["items"][0]["task"]["availableProcessActions"])
                TaskItem.objects.filter(pk=task.pk).update(estimated_completion_date=original_date)
                task.refresh_from_db()
                status, body = self.process(task, decision, user="me" if decision == "extension_withdrawn" else "other",
                    expectedExtensionId=str(task.pending_deadline_extension_id), contentHtml="<p>核对处理</p>")
                self.assertEqual(status, 201, body)
                self.assertEqual(read()["total"], 0)
                self.assertEqual(read()["counts"]["extension"], 0)
                self.assertEqual(read()["moduleCounts"]["todo"], 0)
                task.refresh_from_db()
                self.assertEqual(task.estimated_completion_date, requested_date if decision == "extension_approved" else original_date)

    def test_invalid_leader_and_failed_atomic_accept_leave_no_writes(self):
        task = self.incoming()
        status, body = self.process(task, "intervention_requested", interventionUserId="unknown", contentHtml="<p>请协调</p>")
        self.assertEqual(status, 400, body)
        self.assertEqual(body["code"], "INVALID_INTERVENTION_USER")
        self.assertFalse(TaskLeaderIntervention.objects.exists())
        from .task_permissions import TaskDomainError
        with patch("task_management_api.pool_acceptance.accept", side_effect=TaskDomainError("模拟失败", code="FAIL")):
            status, body = self.process(task, "accepted", expectedCompletionDate=task.estimated_completion_date.isoformat())
        self.assertEqual(status, 400, body)
        self.assertFalse(TaskMindMapDocument.objects.filter(kind="daily").exists())
        self.map.refresh_from_db()
        self.assertEqual(len(self.map.document["nodes"]), 1)
        self.assertFalse(TaskMindMapOperation.objects.exists())

    def test_accept_does_not_reuse_yesterdays_occurrence(self):
        task = self.incoming()
        yesterday = TaskMindMapDocument.objects.create(key="old-daily", scope="person", kind="daily",
            owner_user_id="me", effective_date=self.today - timedelta(days=1), task_ids=[str(task.pk)],
            document=graph.insert(graph.new_document(), [{"id": "old-position", "parentId": "",
                "type": "reference", "taskId": str(task.pk)}], target_id="root"))
        result = self.accept(task)
        self.assertNotEqual(result["placement"]["mapId"], str(yesterday.pk))
        self.assertTrue(result["placement"]["changed"])
        yesterday.refresh_from_db()
        self.assertEqual(len(yesterday.document["nodes"]), 2)

    def test_accept_ignores_memo_custom_and_other_owner_positions_and_appends_at_root(self):
        from .models import TaskUserView
        task = self.incoming()
        view = TaskUserView.objects.create(owner_user_id="me", name="自定义", root_name="自定义")
        for kind, owner, custom in (("memo", "me", None), ("tree", "me", view), ("collection", "other", None)):
            TaskMindMapDocument.objects.create(key=f"optional:{kind}:{owner}", scope="person", kind=kind,
                owner_user_id=owner, view=custom, task_ids=[str(task.pk)], document=graph.insert(graph.new_document(), [
                    {"id": "existing", "parentId": "", "type": "reference", "taskId": str(task.pk)}], target_id="root"))
        today = day_document("me", self.today)
        today.document = graph.insert(today.document, [
            {"id": "folder", "parentId": "", "type": "text", "text": "已有分类"},
            {"id": "child", "parentId": "folder", "type": "text", "text": "已有内容"}], target_id="root")
        today.save(update_fields=["document"])
        result = self.accept(task)
        self.assertTrue(result["placement"]["changed"])
        self.assertEqual(result["placement"]["mapId"], str(today.pk))
        today.refresh_from_db()
        roots = [row for row in today.document["nodes"] if row["parentId"] == "root"]
        self.assertEqual([row["id"] for row in roots], ["folder", result["placement"]["nodeIds"][0]])
        self.assertEqual(TaskMindMapDocument.objects.filter(kind="daily").count(), 1)

    def test_accept_reuses_today_and_future_date_occurrences_without_rearranging_them(self):
        for offset in (0, 5):
            task = self.incoming(start_date=self.today + timedelta(days=offset))
            document = day_document("me", task.start_date)
            document.task_ids = [str(task.pk)]
            document.document = graph.insert(document.document, [
                    {"id": "folder", "parentId": "", "type": "text", "text": "已安排"},
                    {"id": "nested", "parentId": "folder", "type": "reference", "taskId": str(task.pk)}], target_id="root")
            document.save()
            original = document.document
            result = self.accept(task)
            self.assertEqual(result["placement"]["changed"], offset != 0)
            if offset == 0:
                self.assertEqual(result["placement"]["nodeIds"], ["nested"])
            self.assertEqual(result["placement"]["mapContext"]["effectiveDate"], self.today.isoformat())
            document.refresh_from_db()
            self.assertEqual(document.document, original)
            self.map.refresh_from_db()
            self.assertIn(str(task.pk), self.map.task_ids)

    def test_accept_keeps_existing_nested_collection_reference_and_original(self):
        task = self.incoming()
        self.map.document = graph.insert(self.map.document, [
            {"id": "folder", "parentId": "", "type": "text", "text": "已整理"},
            {"id": "nested", "parentId": "folder", "type": "reference", "taskId": str(task.pk)}], target_id="root")
        self.map.task_ids = [str(task.pk)]
        self.map.save()
        arranged = self.map.document
        original = (task.original_document_id, task.original_document_node_id)
        result = self.accept(task)
        self.map.refresh_from_db()
        self.assertEqual(self.map.document, arranged)
        self.assertEqual((task.original_document_id, task.original_document_node_id), original)
        self.assertEqual(result["placement"]["mapContext"]["kind"], "daily")
        self.assertIn(str(self.map.pk), result["placement"]["mapVersions"])

    def test_unavailable_collection_does_not_partially_accept_or_create_dates(self):
        task = self.incoming()
        self.map.deleted_at = timezone.now()
        self.map.save(update_fields=["deleted_at"])
        before = TaskItem.objects.filter(pk=task.pk).values().get()
        status, body = self.process(task, "accepted", expectedCompletionDate=task.estimated_completion_date.isoformat())
        self.assertEqual(status, 404, body)
        self.assertEqual(TaskItem.objects.filter(pk=task.pk).values().get(), before)
        self.assertFalse(TaskMindMapDocument.objects.filter(kind="daily").exists())

    def test_preexisting_extension_does_not_prevent_acceptance(self):
        for offset in (10, 15, 20):
            with self.subTest(offset=offset):
                task = self.incoming()
                requested = self.today + timedelta(days=15)
                status, body = self.process(task, "extension_requested", requestedCompletionDate=requested.isoformat(),
                    contentHtml="<p>确认材料交付后的预计完成日期</p>")
                self.assertEqual(status, 201, body)
                task.refresh_from_db()
                previous = task.pending_deadline_extension_id
                promise = self.today + timedelta(days=offset)
                status, body = self.process(task, "accepted", expectedCompletionDate=promise.isoformat(),
                    contentHtml="<p>确认材料交付后的预计完成日期</p>")
                self.assertEqual(status, 201, body)
                task.refresh_from_db()
                self.assertEqual(task.acceptance_state, "accepted")
                self.assertEqual(task.promised_completion_date, promise)
                self.assertEqual(task.estimated_completion_date, self.today + timedelta(days=10))
                if offset == 10:
                    self.assertIsNone(task.pending_deadline_extension_id)
                elif offset == 15:
                    self.assertEqual(task.pending_deadline_extension_id, previous)
                else:
                    self.assertNotEqual(task.pending_deadline_extension_id, previous)
                self.assertEqual(TaskDeadlineExtension.objects.get(pk=previous).status,
                    "pending" if offset == 15 else "cancelled")

    def test_acceptance_replaces_existing_extension_when_new_reason_changes(self):
        task = self.incoming()
        promised = self.today + timedelta(days=15)
        self.process(task, "extension_requested", requestedCompletionDate=promised.isoformat(),
            contentHtml="<p>原申请说明</p>")
        task.refresh_from_db()
        previous = task.pending_deadline_extension_id
        payload = self.command(task, "accepted", expectedCompletionDate=promised.isoformat(),
            contentHtml="<p><strong>验收条件已确认，按新方案延期</strong></p>")

        status, body = self.process(task, payload=payload)
        self.assertEqual(status, 201, body)
        task.refresh_from_db()
        current = task.pending_deadline_extension
        self.assertNotEqual(current.pk, previous)
        self.assertEqual(current.reason, "验收条件已确认，按新方案延期")
        self.assertEqual(body["item"]["deadlineExtension"]["pending"]["reason"], current.reason)
        old = TaskDeadlineExtension.objects.get(pk=previous)
        self.assertEqual((old.status, old.reason), ("cancelled", "原申请说明"))
        self.assertIsNotNone(old.decided_at)
        self.assertEqual(task.deadline_extensions.filter(status="pending").count(), 1)

        status, replay = self.process(task, payload=payload)
        self.assertEqual(status, 200, replay)
        self.assertTrue(replay["replayed"])
        self.assertEqual(task.deadline_extensions.count(), 2)
        self.assertEqual(task.process_records.filter(action="accepted").count(), 1)
        self.assertEqual(replay["item"]["deadlineExtension"]["pending"]["id"], str(current.pk))

        status, body = self.process(task, "extension_approved", user="other", expectedExtensionId=str(previous))
        self.assertEqual(status, 409, body)
        self.assertEqual(body["code"], "EXTENSION_STALE")
        task.refresh_from_db()
        self.assertEqual(task.pending_deadline_extension_id, current.pk)
        self.assertEqual(task.estimated_completion_date, self.today + timedelta(days=10))

    def test_acceptance_keeps_existing_extension_for_text_equivalent_rich_reason(self):
        task = self.incoming()
        promised = self.today + timedelta(days=15)
        self.process(task, "extension_requested", requestedCompletionDate=promised.isoformat(),
            contentHtml="<p>等待材料交付</p>")
        task.refresh_from_db()
        previous = TaskDeadlineExtension.objects.values().get(pk=task.pending_deadline_extension_id)
        status, body = self.process(task, "accepted", expectedCompletionDate=promised.isoformat(),
            contentHtml="<p><strong>等待材料交付</strong></p>")
        self.assertEqual(status, 201, body)
        task.refresh_from_db()
        self.assertEqual(TaskDeadlineExtension.objects.values().get(pk=task.pending_deadline_extension_id), previous)
        self.assertEqual(task.deadline_extensions.count(), 1)
        self.assertIn("<strong>等待材料交付</strong>", task.process_records.get(action="accepted").content_html)

    def test_failed_acceptance_receipt_restores_previous_extension_and_position(self):
        task = self.incoming()
        promised = self.today + timedelta(days=15)
        self.process(task, "extension_requested", requestedCompletionDate=promised.isoformat(),
            contentHtml="<p>原申请说明</p>")
        task.refresh_from_db()
        tables = (TaskItem, TaskDeadlineExtension, TaskMindMapDocument, TaskMindMapOperation,
            TaskProcessRecord, TaskHistoryLog)
        before = {model: list(model.objects.order_by("pk").values()) for model in tables}
        self.workspace.refresh_from_db()
        revision = self.workspace.revision
        from .task_permissions import TaskDomainError
        with patch.object(TaskMindMapOperation.objects, "create",
                side_effect=TaskDomainError("模拟回执写入失败", code="SIMULATED_RECEIPT_FAILURE")):
            status, body = self.process(task, "accepted", expectedCompletionDate=promised.isoformat(),
                contentHtml="<p>更新后的延期申请说明</p>")
        self.assertEqual(status, 400, body)
        self.assertEqual(body["code"], "SIMULATED_RECEIPT_FAILURE")
        for model in tables:
            self.assertEqual(list(model.objects.order_by("pk").values()), before[model], model.__name__)
        self.workspace.refresh_from_db()
        self.assertEqual(self.workspace.revision, revision)

    def test_reference_before_acceptance_keeps_dates_and_acceptance_reuses_it(self):
        from .task_document_service import execute
        task = self.incoming()
        proposed = self.today + timedelta(days=20)
        today = day_document("me", self.today)
        result = execute(actor(), {"operationId": str(uuid.uuid4()), "orgRevision": 1, "action": "pool-reference",
            "mapId": str(today.pk), "mapVersions": {str(today.pk): today.revision}, "pool": {
                "action": "reference", "taskId": str(task.pk), "taskVersion": task.version,
                "recipient": {"kind": "person", "id": "me"}, "expectedCompletionDate": proposed.isoformat()}})
        task.refresh_from_db()
        self.assertEqual(task.acceptance_state, "pending_acceptance")
        self.assertIsNone(task.promised_completion_date)
        self.assertIsNone(task.pending_deadline_extension_id)
        self.assertFalse(task.process_records.exists())
        status, accepted = self.process(task, "accepted", expectedCompletionDate=proposed.isoformat(),
            contentHtml="<p>需要等待前置工作完成，申请延期</p>")
        self.assertEqual(status, 201, accepted)
        self.assertFalse(accepted["placement"]["changed"])
        self.assertEqual(accepted["placement"]["nodeIds"], result["nodeIds"])
        task.refresh_from_db()
        self.assertEqual(task.promised_completion_date, proposed)
        self.assertEqual(task.estimated_completion_date, self.today + timedelta(days=10))
        self.assertEqual(task.pending_deadline_extension.requested_date, proposed)
        from .task_document_undo import undo
        undo(actor(), {"token": result["undo"]["token"], "orgRevision": 1})
        today.refresh_from_db()
        self.map.refresh_from_db()
        self.assertNotIn(str(task.pk), today.task_ids)
        self.assertIn(str(task.pk), self.map.task_ids)
        task.refresh_from_db()
        self.assertEqual(task.acceptance_state, "accepted")

    def test_department_acceptance_uses_department_tree_and_manager_permission(self):
        TaskDepartmentUsageScope.objects.create(key="custom-departments", rules=[])
        department = TaskDepartment.objects.create(name="接收部门", directory_source="custom", is_selectable=True)
        TaskDepartmentTreePermission.objects.create(department=department, scope_type="employee",
            target_id="me", permission_level="manage")
        TaskDepartmentTreePermission.objects.create(department=department, scope_type="employee",
            target_id="leader", permission_level="view")
        task = self.incoming(assignee_user_id="", assignee_department=department)
        status, body = self.process(task, "accepted", user="leader", expectedCompletionDate=task.estimated_completion_date.isoformat())
        self.assertEqual(status, 403, body)
        result = self.accept(task)
        document = TaskMindMapDocument.objects.get(pk=result["placement"]["mapId"])
        self.assertEqual((document.scope, document.department_id, document.kind), ("department", department.pk, "tree"))
        self.assertFalse(TaskMindMapDocument.objects.filter(kind="daily").exists())

    def test_department_pool_polling_keeps_open_acceptance_version_current(self):
        from .department_work import department_work

        TaskDepartmentUsageScope.objects.create(key="custom-departments", rules=[])
        department = TaskDepartment.objects.create(name="接收部门", directory_source="custom", is_selectable=True)
        TaskDepartmentTreePermission.objects.create(department=department, scope_type="employee",
            target_id="me", permission_level="manage")
        task = self.incoming(assignee_user_id="", assignee_department=department,
            source_scope="company", origin_scope="company")
        before = TaskItem.objects.values().get(pk=task.pk)
        payload = self.command(task, "accepted", expectedCompletionDate=task.estimated_completion_date.isoformat())

        for _ in range(3):
            response = department_work(self.get_request(path=(
                f"/department-work?departmentIds={department.pk}&date={self.today.isoformat()}")))
            self.assertEqual(response.status_code, 200, response.content)
            body = json.loads(response.content)
            item = body["departments"][0]["pool"]["items"][0]["task"]
            self.assertEqual(item["id"], str(task.pk))
            self.assertEqual(item["version"], payload["version"])
            self.assertEqual(item["workflowStage"], payload["expectedWorkflowStage"])
            self.assertEqual(TaskItem.objects.values().get(pk=task.pk), before)

        status, body = self.process(task, payload=payload)
        self.assertEqual(status, 201, body)
        task.refresh_from_db()
        self.assertEqual(task.acceptance_state, "accepted")

    def test_intervention_replay_never_returns_record_after_temporary_access_ends(self):
        task = self.incoming()
        self.process(task, "intervention_requested", interventionUserId="leader", contentHtml="<p>请协调</p>")
        task.refresh_from_db()
        payload = self.command(task, "intervention_continued", expectedInterventionId=str(task.pending_leader_intervention_id),
            contentHtml="<p>继续处理</p>")
        status, body = self.process(task, user="leader", payload=payload)
        self.assertEqual(status, 201, body)
        self.assertEqual(body["task"]["availableProcessActions"], ["progress", "withdrawn"])
        task.refresh_from_db()
        self.process(task, "completed_directly", user="other")
        status, body = self.process(task, user="leader", payload=payload)
        self.assertEqual(status, 200, body)
        self.assertIsNone(body["task"])
        self.assertIsNone(body["record"])
        self.assertEqual(body["unavailableTaskIds"], [str(task.pk)])
        self.assertEqual(task.process_records.filter(action="intervention_continued").count(), 1)

    def test_rich_content_and_new_action_remain_visible_as_manual_process_records(self):
        task = self.incoming()
        content = '<p><strong>请协调资源</strong></p><img src="data:image/png;base64,aGVsbG8=">'
        status, body = self.process(task, "intervention_requested", interventionUserId="leader", contentHtml=content)
        self.assertEqual(status, 201, body)
        record = task.process_records.get(action="intervention_requested")
        self.assertIn("<strong>请协调资源</strong>", record.content_html)
        self.assertIn('<img src="data:image/png;base64,aGVsbG8="', record.content_html)
        self.assertIn("请协调资源", record.content_text)
        self.assertNotIn("介入人员：主管", record.content_text)
        response = api.task_process_records(self.get_request("leader", path=f"/tasks/{task.pk}/process-records?contentOnly=true"), task.pk)
        self.assertEqual(response.status_code, 200, response.content)
        data = json.loads(response.content)
        self.assertEqual(data["total"], 1)
        self.assertTrue(data["processReadState"]["eligible"])

    def test_late_acceptance_stores_sanitized_rich_reason_and_extension_plain_text(self):
        task = self.incoming()
        required = task.estimated_completion_date
        proposed = required + timedelta(days=5)
        content = ('<p><strong>等待材料</strong><br>申请延期五天</p>'
            '<script>unsafeScript()</script><a href="javascript:unsafeLink()">补充说明</a>'
            '<img src="data:image/png;base64,aGVsbG8=" onerror="unsafeImage()">')
        payload = self.command(task, "accepted", expectedCompletionDate=proposed.isoformat(), contentHtml=content)
        status, body = self.process(task, payload=payload)
        self.assertEqual(status, 201, body)
        task.refresh_from_db()
        record = task.process_records.get(action="accepted")
        self.assertIn("<strong>等待材料</strong>", record.content_html)
        self.assertIn('<img src="data:image/png;base64,aGVsbG8="', record.content_html)
        for forbidden in ("<script", "unsafeScript", "javascript:", "onerror", "unsafeImage"):
            self.assertNotIn(forbidden, record.content_html)
        self.assertIn("等待材料", record.content_text)
        self.assertIn("申请延期五天", record.content_text)
        self.assertNotIn("unsafeScript", record.content_text)
        self.assertEqual(task.pending_deadline_extension.reason, record.content_text)
        self.assertEqual(body["item"]["deadlineExtension"]["pending"]["reason"], record.content_text)
        self.assertEqual(body["record"]["contentHtml"], record.content_html)
        self.assertEqual(task.promised_completion_date, proposed)
        self.assertEqual(task.estimated_completion_date, required)
        self.assertEqual(task.acceptance_state, "accepted")
        automatic = task.process_records.get(action="extension_requested")
        self.assertEqual((automatic.content_html, automatic.content_text), ("", ""))
        status, replay = self.process(task, payload=payload)
        self.assertEqual(status, 200, replay)
        self.assertTrue(replay["replayed"])
        self.assertEqual(task.deadline_extensions.count(), 1)
        self.assertEqual(task.process_records.count(), 2)

    def test_generated_extension_audit_does_not_duplicate_manual_note_or_unread_item(self):
        task = self.incoming()
        status, body = self.process(task, "accepted", expectedCompletionDate=(self.today + timedelta(days=20)).isoformat(),
            contentHtml="<p>前置任务延期，申请调整预计日期</p>")
        self.assertEqual(status, 201, body)
        response = api.task_process_records(self.get_request(path=f"/tasks/{task.pk}/process-records?contentOnly=true"), task.pk)
        self.assertEqual(response.status_code, 200, response.content)
        data = json.loads(response.content)
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["items"][0]["action"], "accepted")
        self.assertEqual(data["processReadState"]["unreadCount"], 1)
        self.assertEqual(task.process_records.count(), 2)
        task.refresh_from_db()
        status, body = self.process(task, "extension_approved", user="other", expectedExtensionId=str(task.pending_deadline_extension_id))
        self.assertEqual(status, 201, body)
        self.assertEqual(task.process_records.get(action="extension_approved").content_text, "")

    def test_detailed_history_keeps_system_dates_and_people_without_duplicate_notes(self):
        task = self.incoming()
        promised = self.today + timedelta(days=20)
        status, body = self.process(task, "accepted", expectedCompletionDate=promised.isoformat(),
            contentHtml="<p><strong>接收说明</strong></p>")
        self.assertEqual(status, 201, body)
        task.refresh_from_db()
        status, body = self.process(task, "extension_approved", user="other", expectedExtensionId=str(task.pending_deadline_extension_id))
        self.assertEqual(status, 201, body)
        task.refresh_from_db()
        status, body = self.process(task, "intervention_requested", interventionUserId="leader",
            contentHtml="<p><strong>请协调</strong></p>")
        self.assertEqual(status, 201, body)
        response = api.history(self.get_request(path=f"/history/task/{task.pk}?includeProcess=true"), "task", str(task.pk))
        self.assertEqual(response.status_code, 200, response.content)
        data = json.loads(response.content)
        rows = {row["action"]: row for row in data["items"]}
        self.assertEqual(len(rows), 4)
        for action in ("accepted", "extension_requested", "extension_approved"):
            self.assertIn(promised.isoformat(), rows[action]["summary"])
            self.assertIn("toState", rows[action]["processRecord"])
            self.assertNotIn("接收说明", rows[action]["summary"])
        self.assertIn("<strong>接收说明</strong>", rows["accepted"]["processRecord"]["contentHtml"])
        self.assertIn("介入人员：主管", rows["intervention_requested"]["summary"])
        self.assertNotIn("请协调", rows["intervention_requested"]["summary"])
        self.assertIn("<strong>请协调</strong>", rows["intervention_requested"]["processRecord"]["contentHtml"])

    def test_bulk_due_edits_fail_atomically_and_cannot_clear_due_by_start(self):
        from .node_selection_actions import update_selected_tasks
        mine = self.incoming(created_by_user_id="me", origin_user_id="me", source_user_id="me")
        incoming = self.incoming()
        for changes in ({"estimatedCompletionDate": (self.today + timedelta(days=20)).isoformat()},
                {"startDate": (self.today + timedelta(days=20)).isoformat()}):
            self.workspace.refresh_from_db()
            response = update_selected_tasks(actor(data={"tasks": [{"id": str(task.pk), "version": task.version}
                for task in (mine, incoming)], "changes": changes, "revision": self.workspace.revision, "orgRevision": 1}))
            self.assertEqual(response.status_code, 403, response.content)
            self.assertEqual(json.loads(response.content)["code"], "REQUIRED_COMPLETION_DATE_FORBIDDEN")
            for task in (mine, incoming):
                task.refresh_from_db()
                self.assertEqual(task.estimated_completion_date, self.today + timedelta(days=10))
                self.assertEqual(task.start_date, self.today)
                self.assertEqual(task.version, 1)


@skipUnless(connection.vendor == "postgresql", "PostgreSQL row-lock verification")
class TaskDeadlineConcurrencyTests(DocumentFixture, TransactionTestCase):
    incoming = TaskDeadlineWorkflowTests.incoming
    command = TaskDeadlineWorkflowTests.command
    process = TaskDeadlineWorkflowTests.process

    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()

    def simultaneous(self, task, payloads):
        barrier = Barrier(len(payloads))
        def run(payload):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return self.process(task, payload=payload)
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=len(payloads)) as executor:
            return list(executor.map(run, payloads))

    def test_same_acceptance_retry_only_creates_one_record_and_position(self):
        task = self.incoming(start_date=timezone.localdate() + timedelta(days=2))
        body = self.command(task, "accepted", expectedCompletionDate=task.estimated_completion_date.isoformat())
        results = self.simultaneous(task, [body, body])
        self.assertEqual(sorted(status for status, _ in results), [200, 201], results)
        self.assertEqual(task.process_records.filter(action="accepted").count(), 1)
        self.assertEqual(TaskMindMapOperation.objects.count(), 1)
        documents = list(TaskMindMapDocument.objects.filter(kind="daily", owner_user_id="me"))
        self.assertEqual({row.effective_date for row in documents}, {timezone.localdate(), task.start_date})
        self.assertTrue(all(len(row.document["nodes"]) == 2 for row in documents))

    def test_two_different_late_acceptances_never_overwrite_each_other(self):
        task = self.incoming()
        first = self.command(task, "accepted", expectedCompletionDate=(self.today + timedelta(days=15)).isoformat(),
            contentHtml="<p>等待材料到齐后完成，申请延期</p>")
        second = {**first, "operationId": str(uuid.uuid4()), "expectedCompletionDate": (self.today + timedelta(days=20)).isoformat()}
        results = self.simultaneous(task, [first, second])
        self.assertEqual(sorted(status for status, _ in results), [201, 409], results)
        self.assertEqual(task.process_records.filter(action="accepted").count(), 1)
        self.assertEqual(task.deadline_extensions.filter(status="pending").count(), 1)
        self.assertEqual(TaskMindMapOperation.objects.count(), 1)

    def test_concurrent_extension_requests_produce_one_pending_request(self):
        task = self.incoming()
        first = self.command(task, "extension_requested", requestedCompletionDate=(self.today + timedelta(days=15)).isoformat())
        second = {**first, "operationId": str(uuid.uuid4()), "requestedCompletionDate": (self.today + timedelta(days=20)).isoformat()}
        results = self.simultaneous(task, [first, second])
        self.assertEqual(sorted(status for status, _ in results), [201, 409], results)
        self.assertEqual(task.deadline_extensions.filter(status="pending").count(), 1)
        self.assertEqual(task.process_records.filter(action="extension_requested").count(), 1)
