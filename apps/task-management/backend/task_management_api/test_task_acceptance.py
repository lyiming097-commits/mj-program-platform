"""Acceptance is separately authorized and cannot rewrite planned start dates."""
import importlib
import json
from datetime import timedelta
from types import SimpleNamespace

from django.apps import apps
from django.db import connection
from django.test import TestCase
from django.utils import timezone

from . import task_views as api
from .models import TaskItem, TaskProcessRecord
from .task_acceptance import acceptance_state
from . import test_mixed_text_tree as fixtures


class TaskAcceptanceTests(TestCase):
    def setUp(self):
        self.fixture = fixtures.MixedTextTreeTests()
        self.fixture.setUp()

    def task(self, **changes):
        return TaskItem.objects.create(content="需要接收的任务", origin_scope="person", origin_user_id="owner-1",
            source_scope="person", source_user_id="owner-1", tree_scope="person", tree_user_id="owner-1",
            created_by_user_id="owner-1", assignee_user_id="viewer-1", **changes)

    def action(self, task, action, user="viewer-1", **values):
        payload = {"version": task.version, "expectedWorkflowStage": task.workflow_stage, "action": action, **values}
        req = self.fixture.request("post", "/tasks/process-records", payload, user_id=user, system_admin=False)
        response = api.task_process_records(req, task.pk)
        return response, json.loads(response.content)

    def test_legacy_process_accept_cannot_accept_without_atomic_receiver_placement(self):
        start = timezone.localdate() + timedelta(days=3)
        prior_due = start + timedelta(days=9)
        task = self.task(start_date=start, estimated_completion_date=prior_due)
        self.assertEqual(api._task_workflow_state(task), "pending_acceptance")
        for due in (None, "", "invalid", (start - timedelta(days=1)).isoformat(), prior_due.isoformat()):
            response, body = self.action(task, "accepted", expectedCompletionDate=due)
            self.assertEqual(response.status_code, 409, response.content)
            self.assertEqual(body["code"], "POOL_ACCEPTANCE_COMMAND_REQUIRED")
        self.assertFalse(TaskProcessRecord.objects.filter(task=task).exists())
        task.refresh_from_db()
        self.assertEqual(task.start_date, start)
        self.assertEqual(task.estimated_completion_date, prior_due)
        self.assertEqual(task.acceptance_state, "pending_acceptance")
        self.assertIsNone(task.accepted_at)

    def test_legacy_accept_is_disabled_for_creator_and_recipient_and_pending_cannot_complete(self):
        task = self.task()
        for user in ("owner-1", "viewer-1"):
            response, body = self.action(task, "accepted", user=user, expectedCompletionDate=timezone.localdate().isoformat())
            self.assertEqual(response.status_code, 409, response.content)
            self.assertEqual(body["code"], "POOL_ACCEPTANCE_COMMAND_REQUIRED")
        response, _ = self.action(task, "completed")
        self.assertEqual(response.status_code, 409, response.content)
        self.assertFalse(TaskProcessRecord.objects.filter(task=task, action="accepted").exists())

    def test_decline_rejection_restores_pending_acceptance(self):
        task = self.task()
        response, _ = self.action(task, "abort_requested", contentHtml="<p>无法接手</p>")
        self.assertEqual(response.status_code, 201, response.content)
        task.refresh_from_db()
        self.assertEqual(api._task_workflow_state(task), "pending_confirmation")
        self.assertEqual(acceptance_state(task), "pending_acceptance")
        response, body = self.action(task, "abort_rejected", user="owner-1",
            expectedAbandonRequestId=str(task.pending_abandon_record_id))
        self.assertEqual(response.status_code, 201, response.content)
        task.refresh_from_db()
        self.assertEqual(api._task_workflow_state(task), "pending_acceptance")
        self.assertEqual(body["record"]["toState"], "pending_acceptance")

    def test_progress_does_not_implicitly_accept(self):
        task = self.task(start_date=None)
        response, body = self.action(task, "progress", contentHtml="<p>正在了解任务</p>")
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(body["item"]["acceptanceState"], "pending_acceptance")
        self.assertEqual(body["item"]["workflowState"], "pending_acceptance")
        self.assertEqual(body["record"]["fromState"], "pending_acceptance")
        self.assertEqual(body["record"]["toState"], "pending_acceptance")
        task.refresh_from_db()
        self.assertIsNone(task.accepted_at)
        self.assertIsNone(task.start_date)

    def test_title_date_edits_preserve_acceptance_but_reassignment_resets(self):
        task = self.task()
        TaskItem.objects.filter(pk=task.pk).update(acceptance_state="accepted", accepted_at=timezone.now(),
            accepted_by_user_id="viewer-1")
        task.refresh_from_db()
        accepted_at = task.accepted_at
        task.content = "只改标题"
        task.save(update_fields=["content"])
        self.assertEqual(task.accepted_at, accepted_at)
        task.assignee_user_id = "owner-1"
        task.save(update_fields=["assignee_user_id"])
        self.assertEqual(task.acceptance_state, "accepted")
        self.assertEqual(task.accepted_by_user_id, "owner-1")
        task.assignee_user_id = "viewer-1"
        task.save(update_fields=["assignee_user_id"])
        task.refresh_from_db()
        self.assertEqual(task.acceptance_state, "pending_acceptance")
        self.assertIsNone(task.accepted_at)

    def test_plain_patch_cannot_forge_acceptance(self):
        task = self.task()
        for key, value in (("acceptanceState", "accepted"), ("accepted_at", "2026-11-01"),
                           ("acceptedByUserId", "viewer-1"), ("scheduleState", "processing")):
            response = api.task_item(self.fixture.request("patch", "/tasks", {"version": task.version, key: value},
                user_id="owner-1", system_admin=False), task.pk)
            self.assertEqual(response.status_code, 409, response.content)
        task.refresh_from_db()
        self.assertEqual(task.acceptance_state, "pending_acceptance")

    def test_backfill_preserves_terminal_and_does_not_invent_acceptance_time(self):
        task = self.task(workflow_stage="completed")
        before = (task.workflow_stage, task.ended_at, task.start_date, task.estimated_completion_date)
        migration = importlib.import_module("task_management_api.migrations.0087_task_acceptance")
        migration.preserve_existing_acceptance(apps, SimpleNamespace(connection=connection))
        task.refresh_from_db()
        self.assertEqual(task.acceptance_state, "accepted")
        self.assertIsNone(task.accepted_at)
        self.assertEqual(task.accepted_by_user_id, "")
        self.assertEqual((task.workflow_stage, task.ended_at, task.start_date, task.estimated_completion_date), before)
