from datetime import date
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from scripts.initialize_pool_acceptance_20261123 import ACTOR, OPERATION_ID, run, snapshot
from .models import TaskAssignee, TaskDepartment, TaskHistoryLog, TaskItem, TaskMindMapDocument, TaskMindMapOperation, TaskWorkspace


class PoolAcceptanceInitializationTests(TestCase):
    def setUp(self):
        self.workspace = TaskWorkspace.objects.create(document_storage_version=1)
        self.department = TaskDepartment.objects.create(name="产品部")

    def task(self, **values):
        task = TaskItem.objects.create(content="历史池任务", created_by_user_id="sender",
            source_scope="person", assignee_user_id="receiver", start_date=date(2026, 11, 1),
            estimated_completion_date=date(2026, 12, 1))
        TaskItem.objects.filter(pk=task.pk).update(**{"acceptance_state": "accepted", "accepted_at": timezone.now(),
            "accepted_by_user_id": "receiver", "accepted_by_name": "接收人", **values})
        task.refresh_from_db()
        if task.assignee_user_id:
            TaskAssignee.objects.create(task=task, user_id=task.assignee_user_id)
        return task

    def position(self, task, *, scope="person", kind="daily", owner="receiver", deleted=False):
        return TaskMindMapDocument.objects.create(key=f"map-{TaskMindMapDocument.objects.count()}",
            scope=scope, kind=kind, owner_user_id=owner if scope == "person" else "",
            department=self.department if scope == "department" else None,
            deleted_at=timezone.now() if deleted else None, document={"nodes": [
                {"id": "root", "type": "text", "text": "根", "parentId": ""},
                {"id": "ref", "type": "reference", "taskId": str(task.pk), "parentId": "root"}]})

    def test_only_unplaced_inbox_is_reset_and_task_content_dates_and_positions_remain(self):
        personal = self.task()
        self_owned = self.task(created_by_user_id="receiver")
        department = self.task(source_scope="company", assignee_user_id="", assignee_department_id=self.department.pk)
        protected = [self.task() for _ in range(5)]
        for task, kind in zip(protected[:3], ["daily", "collection", "memo"]):
            self.position(task, kind=kind)
        TaskItem.objects.filter(pk=protected[3].pk).update(assignee_user_id="", assignee_department=self.department,
            source_scope="company")
        TaskAssignee.objects.filter(task=protected[3]).delete()
        self.position(protected[3], scope="department", kind="tree")
        TaskItem.objects.filter(pk=protected[4].pk).update(workflow_stage="completed")
        self.position(personal, kind="pool")
        self.position(personal, owner="other")
        self.position(self_owned, deleted=True)
        documents = list(TaskMindMapDocument.objects.values())
        protected.append(self_owned)
        expected = [personal, department]
        before = {task.pk: snapshot(task) for task in expected}
        plan = run()
        self.assertEqual({change["task"]["id"] for change in plan["changes"]}, set(before))
        self.assertEqual(plan["conflicts"], [])
        self.assertEqual(run(expected_digest=plan["digest"])["changed"], 2)
        changed_fields = {"acceptance_state", "accepted_at", "accepted_by_user_id", "accepted_by_name",
            "version", "actor_user_id", "updated_at"}
        for task in expected:
            task.refresh_from_db()
            self.assertEqual(task.acceptance_state, "pending_acceptance")
            self.assertEqual(task.version, before[task.pk]["version"] + 1)
            self.assertIsNone(task.accepted_at)
            self.assertEqual(task.accepted_by_user_id, "")
            self.assertEqual({key: value for key, value in snapshot(task).items() if key not in changed_fields},
                {key: value for key, value in before[task.pk].items() if key not in changed_fields})
        for task in protected:
            task.refresh_from_db()
            self.assertEqual(task.acceptance_state, "accepted")
        self.assertEqual(list(TaskMindMapDocument.objects.values()), documents)
        self.assertEqual(TaskHistoryLog.objects.filter(actor_user_id=ACTOR).count(), 2)

    def test_external_unassigned_deleted_and_terminal_tasks_are_not_changed(self):
        self.task(record_origin="external")
        self.task(assignee_user_id="")
        self.task(is_deleted=True)
        self.task(workflow_stage="terminated")
        self.task(acceptance_state="pending_acceptance")
        self.assertEqual(run()["changes"], [])

    def test_new_department_sources_do_not_broaden_one_time_old_pool_scope(self):
        self.task(source_scope="person", assignee_user_id="", assignee_department_id=self.department.pk)
        self.assertEqual(run()["changes"], [])

    def test_completed_marker_prevents_resetting_a_future_accepted_task(self):
        self.task()
        run(expected_digest=run()["digest"])
        future = self.task()
        plan = run()
        self.assertTrue(plan["completed"])
        self.assertEqual(run(expected_digest=plan["digest"]), {"changed": 0, "alreadyCompleted": True})
        future.refresh_from_db()
        self.assertEqual(future.acceptance_state, "accepted")

    def test_new_position_invalidates_reviewed_plan_without_partial_updates(self):
        first, second = self.task(), self.task()
        digest = run()["digest"]
        self.position(second)
        with self.assertRaisesRegex(RuntimeError, "Data changed"):
            run(expected_digest=digest)
        first.refresh_from_db()
        self.assertEqual(first.acceptance_state, "accepted")
        self.assertFalse(TaskHistoryLog.objects.exists())

    def test_pending_approval_is_reported_and_entire_apply_is_refused(self):
        first = self.task()
        waiting = self.task(workflow_stage="pending_confirmation", pending_action="complete")
        plan = run()
        self.assertEqual(plan["conflicts"][0]["taskId"], waiting.pk)
        with self.assertRaisesRegex(RuntimeError, "approval flows"):
            run(expected_digest=plan["digest"])
        first.refresh_from_db()
        self.assertEqual(first.acceptance_state, "accepted")

    def test_audit_failure_rolls_back_every_change_and_marker(self):
        task = self.task()
        before = snapshot(task)
        with patch.object(TaskHistoryLog.objects, "create", side_effect=RuntimeError("audit unavailable")):
            with self.assertRaisesRegex(RuntimeError, "audit unavailable"):
                run(expected_digest=run()["digest"])
        task.refresh_from_db()
        self.assertEqual(snapshot(task), before)
        self.assertFalse(TaskMindMapOperation.objects.filter(operation_id=OPERATION_ID).exists())
