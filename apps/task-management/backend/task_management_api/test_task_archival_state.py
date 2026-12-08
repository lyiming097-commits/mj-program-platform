"""Global archive state preserves the terminal outcome and every real position."""
from copy import deepcopy

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from . import task_views as api, test_task_deadline_workflow as fixture
from . import task_document as graph
from .models import TaskItem, TaskMindMapDocument, TaskPersonalArchive, TaskProcessRecord
from .test_task_document_safety import DocumentFixture, actor


class TaskArchivalStateTests(DocumentFixture, TestCase):
    incoming = fixture.TaskDeadlineWorkflowTests.incoming
    command = fixture.TaskDeadlineWorkflowTests.command
    process = fixture.TaskDeadlineWorkflowTests.process

    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()

    def step(self, task, action, **values):
        status, body = self.process(task, action, **values)
        self.assertEqual(status, 201, body)
        task.refresh_from_db()
        return body

    def test_both_terminal_results_archive_and_unarchive_without_changing_task_or_positions(self):
        for stage in ("completed", "terminated"):
            with self.subTest(stage=stage):
                task = self.incoming(workflow_stage=stage)
                self.map.document = graph.insert(self.map.document, [{"id": f"ref-{task.pk}", "parentId": "",
                    "type": "reference", "taskId": str(task.pk)}], target_id="root")
                self.map.task_ids = [*self.map.task_ids, str(task.pk)]
                self.map.save(update_fields=["document", "task_ids"])
                original = deepcopy(task.__dict__)
                positions = list(TaskMindMapDocument.objects.values("id", "document", "revision"))
                archives = list(TaskPersonalArchive.objects.values())
                body = self.step(task, "task_archived")
                self.assertTrue(task.is_archived)
                self.assertEqual(task.workflow_stage, stage)
                self.assertEqual(body["item"]["workflowState"], stage)
                self.assertEqual(body["item"]["workflowStateLabel"], "归档")
                self.assertTrue(body["item"]["isArchived"])
                self.assertEqual(body["record"]["fromState"], stage)
                self.assertEqual(body["record"]["toState"], "archived")
                self.assertEqual(body["record"]["toStateLabel"], "已归档")
                self.assertEqual(body["item"]["availableProcessActions"], ["restarted", "task_unarchived", "progress"])
                for field in ("ended_at", "start_date", "estimated_completion_date", "assignee_user_id", "content"):
                    self.assertEqual(getattr(task, field), original[field])
                for user in ("me", "other"):
                    self.assertTrue(api._serialize_task(task, actor(user), self.workspace)["isArchived"])
                self.step(task, "progress", contentHtml="<p>归档后补充登记</p>")
                self.assertTrue(task.is_archived)
                self.assertEqual(task.process_records.latest("id").to_stage, "archived")
                restored = self.step(task, "task_unarchived", user="other")
                self.assertFalse(task.is_archived)
                self.assertEqual(restored["record"]["fromState"], "archived")
                self.assertEqual(restored["record"]["toState"], stage)
                self.assertEqual(task.ended_at, original["ended_at"])
                self.assertEqual(list(TaskMindMapDocument.objects.values("id", "document", "revision")), positions)
                self.assertEqual(list(TaskPersonalArchive.objects.values()), archives)

    def test_restarting_archived_tasks_clears_global_mark(self):
        for stage in ("completed", "terminated"):
            task = self.incoming(workflow_stage=stage, is_archived=True)
            body = self.step(task, "restarted", contentHtml="<p>继续处理</p>")
            self.assertFalse(task.is_archived)
            self.assertEqual(task.workflow_stage, "processing")
            self.assertIsNone(task.ended_at)
            self.assertEqual(body["record"]["fromState"], "archived")
            self.assertNotIn("task_archived", body["item"]["availableProcessActions"])

    def test_active_pending_duplicate_and_stale_commands_do_not_write(self):
        for changes in ({}, {"workflow_stage": "pending_confirmation", "pending_action": "complete"},
                        {"workflow_stage": "pending_confirmation", "pending_action": "terminate"}):
            task = self.incoming(**changes)
            for action in ("task_archived", "task_unarchived"):
                status, body = self.process(task, action)
                self.assertEqual(status, 409, body)
                self.assertEqual(body["code"], "PROCESS_ACTION_NOT_AVAILABLE")
                self.assertFalse(task.process_records.exists())
        task = self.incoming(workflow_stage="completed")
        stale = self.command(task, "task_archived")
        self.step(task, "task_archived")
        count = TaskProcessRecord.objects.count()
        status, body = self.process(task, payload=stale)
        self.assertEqual(status, 409, body)
        status, body = self.process(task, "task_archived")
        self.assertEqual((status, body["code"]), (409, "PROCESS_ACTION_NOT_AVAILABLE"))
        self.assertEqual(TaskProcessRecord.objects.count(), count)

    def test_archive_uses_restart_permissions_and_cannot_be_patched(self):
        task = self.incoming(workflow_stage="terminated")
        for user in ("me", "other"):
            self.assertIn("task_archived", api._available_task_process_actions(task, actor(user)))
        for user in ("viewer", "admin"):
            request = actor(user, data=self.command(task, "task_archived"))
            request._task_company_admin = user == "admin"
            request.META["HTTP_X_TASK_ADMINISTRATOR_MODE"] = "1"
            response = api.task_process_records(request, task.pk)
            self.assertIn(response.status_code, (403, 404), response.content)
        for key in ("isArchived", "is_archived"):
            response = api.task_item(actor("other", method="patch", data={
                "version": task.version, "revision": str(self.workspace.revision), "orgRevision": 1, key: True,
            }), task.pk)
            self.assertEqual(response.status_code, 409, response.content)
        task.refresh_from_db()
        self.assertFalse(task.is_archived)
        self.assertFalse(task.process_records.exists())

    def test_database_rejects_archiving_an_active_task(self):
        task = self.incoming()
        with self.assertRaises(IntegrityError), transaction.atomic():
            TaskItem.objects.filter(pk=task.pk).update(is_archived=True)

    def test_ordinary_content_save_preserves_archive_but_an_actual_restart_clears_it(self):
        task = self.incoming(workflow_stage="completed", is_archived=True)
        ended_at = task.ended_at
        task.workflow_stage = "processing"  # Unsubmitted editor value must not affect a partial save.
        task.content = "归档后补充标题"
        task.save(update_fields=["content"])
        task.refresh_from_db()
        self.assertEqual((task.workflow_stage, task.is_archived, task.ended_at), ("completed", True, ended_at))
        task.workflow_stage = "processing"
        task.save(update_fields=["workflow_stage"])
        task.refresh_from_db()
        self.assertFalse(task.is_archived)
        self.assertIsNone(task.ended_at)

    def test_confirm_completion_is_not_archiving_and_preserves_snapshot(self):
        task = self.incoming(workflow_stage="pending_confirmation", pending_action="complete")
        result = self.step(task, "archived", user="other")
        self.assertEqual(task.workflow_stage, "completed")
        self.assertFalse(result["item"]["isArchived"])
        archives = list(TaskPersonalArchive.objects.values())
        self.assertTrue(archives)
        self.step(task, "task_archived")
        self.step(task, "task_unarchived")
        self.assertEqual(list(TaskPersonalArchive.objects.values()), archives)
