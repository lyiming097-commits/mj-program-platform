"""Real schema upgrade and concurrent acknowledgement against disposable databases."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
import json
import uuid
from threading import Barrier
from unittest import skipUnless

from django.db import close_old_connections, connection, connections
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.utils import timezone

from . import task_views as api
from .models import TaskItem, TaskMindMapDocument, TaskProcessRecord
from .task_document_service import execute
from .test_task_document_safety import DocumentFixture, actor


class TaskAcceptanceMigrationTests(TransactionTestCase):
    def test_real_upgrade_accepts_existing_local_tasks_without_fabricating_history(self):
        before = [("task_management_api", "0086_task_mindmap_documents")]
        after = [("task_management_api", "0087_task_acceptance")]
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(latest))
        executor.migrate(before)
        try:
            old_task = executor.loader.project_state(before).apps.get_model("task_management_api", "TaskItem")
            ids = []
            for stage, pending in [("processing", ""), ("pending_confirmation", "complete"),
                    ("completed", ""), ("terminated", "")]:
                task = old_task.objects.create(content=stage, created_by_user_id="sender",
                    assignee_user_id="recipient", origin_scope="person", origin_user_id="sender",
                    start_date=date(2026, 11, 20), estimated_completion_date=date(2026, 12, 1),
                    workflow_stage=stage, pending_action=pending)
                ids.append((task.pk, stage, pending))
            unassigned = old_task.objects.create(content="历史未分配", created_by_user_id="sender")
            external = old_task.objects.create(content="外部任务", record_origin="external")
        finally:
            MigrationExecutor(connection).migrate(after)
        upgraded = MigrationExecutor(connection).loader.project_state(after).apps
        migrated_task = upgraded.get_model("task_management_api", "TaskItem")
        for task_id, stage, pending in ids:
            task = migrated_task.objects.get(pk=task_id)
            self.assertEqual(task.acceptance_state, "accepted")
            self.assertIsNone(task.accepted_at)
            self.assertEqual((task.accepted_by_user_id, task.accepted_by_name), ("", ""))
            self.assertEqual((task.workflow_stage, task.pending_action), (stage, pending))
            self.assertEqual((task.start_date, task.estimated_completion_date), (date(2026, 11, 20), date(2026, 12, 1)))
        self.assertEqual(api._task_workflow_state(migrated_task.objects.get(pk=unassigned.pk)), "unassigned")
        self.assertEqual(migrated_task.objects.get(pk=external.pk).acceptance_state, "pending_acceptance")
        self.assertEqual(upgraded.get_model("task_management_api", "TaskProcessRecord").objects.count(), 0)


@skipUnless(connection.vendor == "postgresql", "Row-lock acceptance regression requires PostgreSQL")
class TaskAcceptanceConcurrencyTests(DocumentFixture, TransactionTestCase):
    def test_simultaneous_acceptance_commits_one_record_and_one_promise(self):
        created = execute(actor(), self.command(action="create", type="task", task={
            "content": "两个窗口同时接收", "assigneeUserIds": ["other"], "startDate": ""}))
        task = TaskItem.objects.get(pk=created["taskId"])
        self.workspace.refresh_from_db()
        from .task_document_workspace import context_document
        context = {"scope": "person", "kind": "daily", "ownerUserId": "other",
            "effectiveDate": timezone.localdate().isoformat()}
        document = context_document(actor("other"), context, self.workspace)
        payload = {"action": "accepted", "orgRevision": 1, "revision": self.workspace.revision,
            "version": task.version, "expectedWorkflowStage": task.workflow_stage}
        barrier = Barrier(2)

        def accept(due):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                response = api.task_process_records(actor("other", data={**payload,
                    "operationId": str(uuid.uuid4()), "expectedCompletionDate": due}), task.pk)
                return response.status_code, json.loads(response.content), due
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(accept, ["2099-12-30", "2099-12-31"]))
        self.assertEqual(sorted(status for status, _, _ in results), [201, 409], results)
        success = next(row for row in results if row[0] == 201)
        task.refresh_from_db()
        self.assertEqual(task.promised_completion_date.isoformat(), success[2])
        self.assertIsNone(task.estimated_completion_date)
        self.assertIsNone(task.start_date)
        self.assertEqual(task.acceptance_state, "accepted")
        self.assertEqual(task.accepted_by_user_id, "other")
        self.assertEqual(task.version, payload["version"] + 1)
        self.assertEqual(TaskProcessRecord.objects.filter(task=task, action="accepted").count(), 1)
        target = TaskMindMapDocument.objects.get(pk=document.pk)
        self.assertEqual(sum(row.get("taskId") == str(task.pk) for row in target.document["nodes"]), 1)
