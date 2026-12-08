from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from scripts.repair_self_acceptance_20261130 import ACTOR, OPERATION_ID, run, snapshot
from .models import TaskAssignee, TaskDepartment, TaskHistoryLog, TaskItem, TaskMindMapDocument, TaskMindMapOperation, TaskWorkspace
from .task_acceptance import acceptance_state, schedule_state
from .task_pool import eligible


class SelfAcceptanceRepairTests(TestCase):
    def setUp(self):
        self.workspace = TaskWorkspace.objects.create(document_storage_version=1)

    def task(self, **fields):
        task = TaskItem.objects.create(content="本人发起本人负责", created_by_user_id="me", created_by_name="本人",
            assignee_user_id="me", source_scope="person", origin_scope="person")
        TaskItem.objects.filter(pk=task.pk).update(**{"acceptance_state": "pending_acceptance", "accepted_at": None,
            "accepted_by_user_id": "", "accepted_by_name": "", **fields})
        task.refresh_from_db()
        if task.assignee_user_id:
            TaskAssignee.objects.create(task=task, user_id=task.assignee_user_id)
        return task

    def test_repair_preserves_content_dates_and_documents_and_removes_self_tasks_from_pool(self):
        today = timezone.localdate()
        tasks = [self.task(start_date=start, estimated_completion_date=today + timedelta(days=30))
            for start in (None, today, today - timedelta(days=1), today + timedelta(days=1))]
        TaskMindMapDocument.objects.create(key="custom", scope="person", owner_user_id="me", document={"nodes": [
            {"id": "root", "type": "text", "text": "视图2", "parentId": ""},
            *[{"id": f"task-{task.pk}", "type": "task", "taskId": str(task.pk), "parentId": "root"} for task in tasks]]})
        maps = list(TaskMindMapDocument.objects.values())
        before = {task.pk: snapshot(task) for task in tasks}
        plan = run()
        self.assertEqual(plan["conflicts"], [])
        self.assertEqual(len(plan["changes"]), 4)
        self.assertEqual(run(expected_digest=plan["digest"])["changed"], 4)
        allowed = {"acceptance_state", "accepted_at", "accepted_by_user_id", "accepted_by_name",
            "version", "actor_user_id", "updated_at"}
        for task, expected in zip(tasks, ("not_started", "processing", "processing", "not_started")):
            task.refresh_from_db()
            self.assertEqual(acceptance_state(task), "accepted")
            self.assertEqual(schedule_state(task), expected)
            self.assertFalse(eligible(task, "me"))
            self.assertEqual(task.accepted_by_user_id, "me")
            self.assertEqual(task.version, before[task.pk]["version"] + 1)
            self.assertEqual({k: v for k, v in snapshot(task).items() if k not in allowed},
                {k: v for k, v in before[task.pk].items() if k not in allowed})
        self.assertEqual(list(TaskMindMapDocument.objects.values()), maps)
        self.assertEqual(TaskHistoryLog.objects.filter(actor_user_id=ACTOR).count(), 4)
        self.assertFalse(tasks[0].process_records.exists(), "automatic correction is not a fabricated manual receipt")

    def test_other_people_unassigned_department_external_deleted_text_and_terminal_are_untouched(self):
        department = TaskDepartment.objects.create(name="部门")
        tasks = [self.task(**fields) for fields in (
            {"assignee_user_id": "other"}, {"assignee_user_id": ""},
            {"origin_scope": "department", "origin_department_id": department.pk},
            {"assignee_user_id": "", "assignee_department_id": department.pk},
            {"record_origin": "external"}, {"is_deleted": True},
            {"is_task": False, "workflow_stage": "", "assignee_user_id": "", "start_date": None,
                "estimated_completion_date": None},
            {"workflow_stage": "completed"}, {"workflow_stage": "terminated"}, {"acceptance_state": "accepted"})]
        before = [snapshot(task) for task in tasks]
        self.assertEqual(run()["changes"], [])
        self.assertEqual(run(expected_digest=run()["digest"])["changed"], 0)
        for task, original in zip(tasks, before):
            task.refresh_from_db()
            self.assertEqual(snapshot(task), original)

    def test_canonical_only_assignment_is_repaired_without_filling_scalar(self):
        task = self.task(assignee_user_id="")
        TaskAssignee.objects.create(task=task, user_id="me")
        self.assertEqual(run(expected_digest=run()["digest"])["changed"], 1)
        task.refresh_from_db()
        self.assertEqual(task.assignee_user_id, "")
        self.assertEqual(task.acceptance_state, "accepted")

    def test_conflicting_assignment_or_pending_flow_refuses_the_entire_plan(self):
        valid = self.task()
        inconsistent = self.task()
        TaskAssignee.objects.filter(task=inconsistent).update(user_id="other")
        waiting = self.task(workflow_stage="pending_confirmation", pending_action="complete")
        plan = run()
        self.assertEqual({row["taskId"] for row in plan["conflicts"]}, {inconsistent.pk, waiting.pk})
        with self.assertRaisesRegex(RuntimeError, "Conflicting"):
            run(expected_digest=plan["digest"])
        valid.refresh_from_db()
        self.assertEqual(valid.acceptance_state, "pending_acceptance")
        self.assertFalse(TaskMindMapOperation.objects.exists())

    def test_changed_task_or_assignment_invalidates_reviewed_plan(self):
        task = self.task()
        digest = run()["digest"]
        TaskItem.objects.filter(pk=task.pk).update(content="并发编辑")
        with self.assertRaisesRegex(RuntimeError, "Data changed"):
            run(expected_digest=digest)
        digest = run()["digest"]
        TaskAssignee.objects.filter(task=task).update(user_id="other")
        with self.assertRaisesRegex(RuntimeError, "Data changed"):
            run(expected_digest=digest)
        self.assertFalse(TaskHistoryLog.objects.exists())

    def test_audit_failure_rolls_back_data_revision_and_completion_marker(self):
        task = self.task()
        before = snapshot(task)
        revision = self.workspace.revision
        with patch.object(TaskHistoryLog.objects, "create", side_effect=RuntimeError("audit unavailable")):
            with self.assertRaisesRegex(RuntimeError, "audit unavailable"):
                run(expected_digest=run()["digest"])
        task.refresh_from_db()
        self.workspace.refresh_from_db()
        self.assertEqual(snapshot(task), before)
        self.assertEqual(self.workspace.revision, revision)
        self.assertFalse(TaskMindMapOperation.objects.filter(operation_id=OPERATION_ID).exists())

    def test_completed_marker_keeps_future_tasks_untouched(self):
        self.task()
        run(expected_digest=run()["digest"])
        future = self.task()
        plan = run()
        self.assertTrue(plan["completed"])
        self.assertEqual(run(expected_digest=plan["digest"]), {"changed": 0, "alreadyCompleted": True})
        future.refresh_from_db()
        self.assertEqual(future.acceptance_state, "pending_acceptance")

    def test_unchanged_assignment_does_not_auto_accept_department_origin_or_inconsistent_rows(self):
        department = self.task(origin_scope="department")
        inconsistent = self.task()
        TaskAssignee.objects.filter(task=inconsistent).update(user_id="other")
        for task in (department, inconsistent):
            task.save(update_fields=["assignee_user_id"])
            task.refresh_from_db()
            self.assertEqual(task.acceptance_state, "pending_acceptance")
