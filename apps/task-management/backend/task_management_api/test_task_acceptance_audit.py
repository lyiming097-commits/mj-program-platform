"""Adversarial acceptance regression checks; no production fixtures are used."""
from datetime import timedelta
import uuid

from django.test import TestCase
from django.utils import timezone

from . import task_views as api
from .models import TaskDepartment, TaskItem, TaskProcessRecord
from .task_document_service import execute
from .test_task_document_safety import DocumentFixture, actor


class AssignmentWriteBoundaryTests(TestCase):
    def task(self):
        task = TaskItem.objects.create(content="已接收任务", origin_scope="person", origin_user_id="creator",
            created_by_user_id="creator", tree_scope="person", tree_user_id="creator",
            assignee_user_id="receiver")
        TaskItem.objects.filter(pk=task.pk).update(acceptance_state="accepted", accepted_at=timezone.now(),
            accepted_by_user_id="receiver")
        task.refresh_from_db()
        return task

    def test_title_save_cannot_mark_unsaved_assignment_as_persisted(self):
        task = self.task()
        task.assignee_user_id = "replacement"
        task.content = "先只保存标题"
        task.save(update_fields=["content"])
        self.assertEqual(TaskItem.objects.get(pk=task.pk).assignee_user_id, "receiver")
        task.save(update_fields=["assignee_user_id"])
        task.refresh_from_db()
        self.assertEqual(task.assignee_user_id, "replacement")
        self.assertEqual(task.acceptance_state, "pending_acceptance")
        self.assertIsNone(task.accepted_at)

    def test_unsaved_department_cannot_cancel_approval_on_noop_assignment_save(self):
        task = self.task()
        TaskItem.objects.filter(pk=task.pk).update(workflow_stage="pending_confirmation", pending_action="complete")
        task.refresh_from_db()
        department = TaskDepartment.objects.create(name="未保存的部门")
        task.assignee_department = department
        task.save(update_fields=["assignee_user_id"])
        task.refresh_from_db()
        self.assertIsNone(task.assignee_department_id)
        self.assertEqual(task.acceptance_state, "accepted")
        self.assertEqual(task.workflow_stage, "pending_confirmation")
        self.assertEqual(task.pending_action, "complete")

    def test_partial_refresh_updates_only_refreshed_assignment_snapshot(self):
        task = self.task()
        TaskItem.objects.filter(pk=task.pk).update(assignee_user_id="replacement", accepted_by_user_id="replacement")
        task.refresh_from_db(fields=["assignee_user_id", "accepted_by_user_id"])
        task.save(update_fields=["assignee_user_id"])
        task.refresh_from_db()
        self.assertEqual(task.acceptance_state, "accepted")
        self.assertEqual(task.accepted_by_user_id, "replacement")

    def test_reassignment_to_creator_auto_accepts_and_ignores_unsaved_department(self):
        task = self.task()
        task.assignee_department = TaskDepartment.objects.create(name="未保存的部门")
        task.assignee_user_id = "creator"
        task.save(update_fields=["assignee_user_id"])
        task.refresh_from_db()
        self.assertIsNone(task.assignee_department_id)
        self.assertEqual(task.acceptance_state, "accepted")
        self.assertEqual(task.accepted_by_user_id, "creator")
        self.assertIsNotNone(task.accepted_at)

    def test_title_save_cannot_clear_due_date_for_unsaved_start(self):
        task = self.task()
        task.estimated_completion_date = timezone.localdate() + timedelta(days=10)
        task.save(update_fields=["estimated_completion_date"])
        due = task.estimated_completion_date
        task.start_date = due + timedelta(days=1)
        task.save(update_fields=["content"])
        task.refresh_from_db()
        self.assertEqual(task.estimated_completion_date, due)

    def test_partial_start_write_compares_persisted_due_not_unsaved_due(self):
        task = self.task()
        task.estimated_completion_date = timezone.localdate() + timedelta(days=10)
        task.save(update_fields=["estimated_completion_date"])
        task.start_date = timezone.localdate() + timedelta(days=20)
        task.estimated_completion_date = timezone.localdate() + timedelta(days=30)
        task.save(update_fields=["start_date"])
        task.refresh_from_db()
        self.assertIsNone(task.estimated_completion_date)

    def test_unsaved_empty_due_cannot_clear_due_metadata_on_title_save(self):
        task = self.task()
        task.estimated_completion_date = timezone.localdate() + timedelta(days=10)
        task.save(update_fields=["estimated_completion_date"])
        stamp = task.estimated_completion_set_at
        task.estimated_completion_date = None
        task.save(update_fields=["content"])
        task.refresh_from_db()
        self.assertIsNotNone(task.estimated_completion_date)
        self.assertEqual(task.estimated_completion_set_at, stamp)

    def test_unsaved_pending_stage_cannot_restart_terminal_task_on_reassignment(self):
        task = self.task()
        task.workflow_stage = "completed"
        task.save(update_fields=["workflow_stage"])
        stamp = task.ended_at
        task.workflow_stage = "pending_confirmation"
        task.assignee_user_id = "replacement"
        task.save(update_fields=["assignee_user_id"])
        task.refresh_from_db()
        self.assertEqual(task.workflow_stage, "completed")
        self.assertEqual(task.ended_at, stamp)

    def test_unsaved_stage_cannot_change_ended_time_on_title_save(self):
        task = self.task()
        task.workflow_stage = "completed"
        task.save(update_fields=["content"])
        task.refresh_from_db()
        self.assertEqual(task.workflow_stage, "processing")
        self.assertIsNone(task.ended_at)


class CanonicalAcceptanceTests(DocumentFixture, TestCase):
    def test_canonical_recipient_controls_acceptance_when_legacy_column_is_stale(self):
        result = execute(actor(), self.command(action="create", type="task",
            task={"content": "双存负责人差异", "assigneeUserIds": ["other"], "startDate": ""}))
        task = TaskItem.objects.get(pk=result["taskId"])
        for stale_user in ("me", ""):
            with self.subTest(stale_user=stale_user):
                TaskItem.objects.filter(pk=task.pk).update(assignee_user_id=stale_user)
                task.refresh_from_db()
                self.assertEqual(api._task_assignee_items(task)[0]["userId"], "other")
                self.assertEqual(api._task_workflow_state(task), "pending_acceptance")
                self.assertNotIn("accepted", api._available_task_process_actions(task, actor()))
                self.assertIn("accepted", api._available_task_process_actions(task, actor("other")))
                from .task_permissions import can_accept_task
                self.assertTrue(can_accept_task(actor("other"), task, self.workspace))
                self.assertFalse(can_accept_task(actor(), task, self.workspace))
        self.workspace.refresh_from_db()
        payload = {"action": "accepted", "version": task.version, "revision": self.workspace.revision,
            "orgRevision": 1, "expectedWorkflowStage": "processing", "expectedCompletionDate": "2099-12-31"}
        denied = api.task_process_records(actor(data=payload), task.pk)
        self.assertEqual(denied.status_code, 409, denied.content)
        response = api.task_process_records(actor("other", data={**payload,
            "operationId": str(uuid.uuid4())}), task.pk)
        self.assertEqual(response.status_code, 201, response.content)
        task.refresh_from_db()
        self.assertEqual(task.accepted_by_user_id, "other")

    def test_creation_record_snapshots_pending_and_unassigned_states(self):
        for assignees, expected in (([], "unassigned"), (["other"], "pending_acceptance"), (["me"], "not_started")):
            result = execute(actor(), self.command(action="create", type="task",
                task={"content": "创建时真实阶段", "assigneeUserIds": assignees, "startDate": ""}))
            record = TaskProcessRecord.objects.get(task_id=result["taskId"], action="created")
            self.assertEqual((record.from_stage, record.to_stage), (expected, expected))

    def test_external_workflow_cannot_use_local_acceptance_actions(self):
        task = TaskItem.objects.create(content="来源系统任务", record_origin="external", origin_scope="person",
            origin_user_id="me", created_by_user_id="me", assignee_user_id="me")
        for stage in ("processing", "pending_confirmation", "completed", "terminated"):
            task.workflow_stage = stage
            task.pending_action = "complete" if stage == "pending_confirmation" else ""
            self.assertEqual(api._available_task_process_actions(task, actor()), [])
