from datetime import date, datetime, timedelta, timezone as dt_timezone
from unittest.mock import patch

from django.test import TestCase

from . import task_reminders as reminders, test_mixed_text_tree as fixtures
from .models import TaskAssignee, TaskDailyCollaborationEntry, TaskItem


class DailyCollaborationTests(TestCase):
    now = datetime(2026, 11, 16, 4, tzinfo=dt_timezone.utc)
    owner = "owner-1"

    def setUp(self):
        self.fixture = fixtures.MixedTextTreeTests()
        self.fixture.setUp()
        clock = patch("django.utils.timezone.now", return_value=self.now)
        clock.start()
        self.addCleanup(clock.stop)

    def task(self, title="待处理", *, incoming=True, due=date(2026, 11, 16), stage="processing"):
        task = self.fixture.make_task(title)
        task.created_by_user_id = "admin-1" if incoming else self.owner
        task.source_scope = "person"
        task.source_user_id = task.created_by_user_id
        task.assignee_user_id = self.owner if incoming else "viewer-1"
        task.estimated_completion_date = due
        task.workflow_stage = stage
        task.pending_action = "complete" if stage == "pending_confirmation" else ""
        task.save()
        # Existing work is already accepted. Arrange its requested review only
        # after changing the recipient, just as the real workflow does.
        TaskItem.objects.filter(pk=task.pk).update(acceptance_state="accepted", workflow_stage=stage,
            pending_action="complete" if stage == "pending_confirmation" else "")
        task.refresh_from_db()
        TaskAssignee.objects.filter(task=task).delete()
        return task

    def call(self, day="2026-11-16", *, user=None, admin=False, extra=""):
        query = f"?dailyBoard={day}" if day else "?"
        request = self.fixture.request("get", f"/task-reminders{query}{extra}",
            user_id=user or self.owner, system_admin=admin)
        response = reminders.task_reminders(request)
        return response.status_code, self.fixture.payload(response)

    def board(self, **kwargs):
        code, response = self.call(**kwargs)
        self.assertEqual(code, 200, response)
        return response["reminders"]["dailyBoard"]["items"]

    def notice(self, task):
        return reminders.create_reminder(task, self.owner, source="test", event=str(task.pk),
            reason="交办提醒", user_id="admin-1", actor_id="admin-1")[0]

    def test_admit_only_eligible_unfinished_tasks_without_changing_plans(self):
        incoming = self.task()
        outgoing = self.task(incoming=False)
        future = self.task(due=None)
        future.start_date = date(2026, 11, 19)
        future.save()
        self.notice(future)
        pending = self.task(stage="pending_confirmation", incoming=False, due=None)
        ended = self.task(stage="completed")
        self.notice(ended)
        self.task(stage="terminated")
        self.task(due=None)  # No reminder reason.
        before_revision = self.fixture.workspace.revision
        with patch("task_management_api.task_views._available_task_process_actions", return_value=["archived"]):
            items = self.board()
        self.assertEqual({row["task"]["id"] for row in items}, {str(t.pk) for t in [incoming, outgoing, future, pending]})
        self.assertTrue(all(row["admitted"] for row in items))
        self.assertEqual(TaskDailyCollaborationEntry.objects.count(), 4)
        self.board()
        self.assertEqual(TaskDailyCollaborationEntry.objects.count(), 4)
        incoming.refresh_from_db()
        self.fixture.workspace.refresh_from_db()
        self.assertEqual(incoming.version, 1)
        self.assertEqual(self.fixture.workspace.revision, before_revision)

    def test_terminal_tasks_survive_reload_only_if_admitted_today(self):
        tasks = [self.task(), self.task(incoming=False)]
        self.assertEqual({row["task"]["id"] for row in self.board()}, {str(task.pk) for task in tasks})
        for task, stage in zip(tasks, ["completed", "terminated"]):
            TaskItem.objects.filter(pk=task.pk).update(workflow_stage=stage, ended_at=self.now)
        self.task(stage="completed")
        self.task(stage="terminated")
        items = self.board()
        self.assertEqual({row["task"]["id"] for row in items}, {str(task.pk) for task in tasks})
        self.assertEqual({row["task"]["workflowStage"] for row in items}, {"completed", "terminated"})
        self.assertTrue(all(row["admitted"] for row in items))

    def test_pending_review_enters_both_directions_without_deadlines_events_or_review_actions(self):
        incoming = self.task(stage="pending_confirmation", due=None)
        outgoing = self.task(stage="pending_confirmation", incoming=False, due=date(2026, 11, 29))
        self.task(due=None)
        self.task(incoming=False, due=date(2026, 11, 29))
        with patch("task_management_api.task_views._available_task_process_actions", return_value=[]):
            rows = self.board()
        self.assertEqual({(row["task"]["id"], row["relationship"]) for row in rows},
            {(str(incoming.pk), "incoming"), (str(outgoing.pk), "outgoing")})
        self.assertTrue(all(row["admitted"] for row in rows))
        self.assertTrue(all(row["task"]["availableProcessActions"] == [] for row in rows))
        self.assertEqual(TaskDailyCollaborationEntry.objects.count(), 2)
        with patch("task_management_api.task_views.can_view_task", return_value=False):
            self.assertEqual(self.board(), [], "pending state never bypasses content permissions")
        TaskItem.objects.filter(pk=incoming.pk).update(workflow_stage="processing", pending_action="")
        TaskItem.objects.filter(pk=outgoing.pk).update(workflow_stage="completed", pending_action="", ended_at=self.now)
        rows = self.board()
        self.assertEqual([row["task"]["id"] for row in rows], [str(outgoing.pk)],
            "returning to processing needs a reason; completion retains today's admission")

    def test_terminal_unread_and_old_notices_never_seed_board(self):
        task = self.task(stage="completed")
        self.notice(task)
        with patch("task_management_api.task_daily_collaboration.read_summary", return_value={"unreadCount": 3}):
            self.assertEqual(self.board(), [])
        self.assertFalse(TaskDailyCollaborationEntry.objects.exists())
        # The generic inbox remains independent; only the daily board changed.
        _, data = self.call(day=None)
        self.assertEqual(len(data["reminders"]["items"]), 1)
        self.assertNotIn("dailyBoard", data["reminders"])

    def test_retention_ends_at_shanghai_midnight_not_utc_midnight(self):
        task = self.task()
        self.board()
        TaskItem.objects.filter(pk=task.pk).update(workflow_stage="completed", ended_at=self.now)
        midnight = datetime(2026, 11, 16, 16, tzinfo=dt_timezone.utc)
        with patch("django.utils.timezone.now", return_value=midnight - timedelta(microseconds=1)):
            self.assertEqual(len(self.board()), 1)
        with patch("django.utils.timezone.now", return_value=midnight):
            self.assertEqual(self.board(day="2026-11-17"), [])
            self.assertEqual(self.board(), [], "a stale browser date cannot request yesterday's board")
        self.assertEqual(TaskDailyCollaborationEntry.objects.count(), 1)

    def test_restarted_task_requires_a_current_reason_but_keeps_today_admission(self):
        task = self.task(due=None)
        notice = self.notice(task)
        self.board()
        notice.dismissed_at = self.now
        notice.save()
        self.assertEqual(self.board(), [])
        TaskItem.objects.filter(pk=task.pk).update(workflow_stage="completed", ended_at=self.now)
        self.assertEqual(len(self.board()), 1)
        TaskItem.objects.filter(pk=task.pk).update(workflow_stage="processing", ended_at=None)
        self.assertEqual(self.board(), [])

    def test_current_permissions_deleted_labels_and_relationships_are_rechecked(self):
        task = self.task()
        self.board()
        TaskItem.objects.filter(pk=task.pk).update(workflow_stage="completed")
        with patch("task_management_api.task_views.can_view_task", return_value=False):
            self.assertEqual(self.board(), [])
        TaskItem.objects.filter(pk=task.pk).update(is_deleted=True)
        self.assertEqual(self.board(), [])
        TaskItem.objects.filter(pk=task.pk).update(is_deleted=False, is_task=False, workflow_stage="",
            estimated_completion_date=None, start_date=None, assignee_user_id="")
        self.assertEqual(self.board(), [])
        TaskItem.objects.filter(pk=task.pk).update(is_task=True, workflow_stage="completed", assignee_user_id="viewer-1")
        self.assertEqual(self.board(), [])
        # Swapping the direction does not import an already-ended task there.
        TaskItem.objects.filter(pk=task.pk).update(created_by_user_id=self.owner)
        self.assertEqual(self.board(), [])

    def test_supervised_read_is_read_only_and_cannot_create_owner_admissions(self):
        task = self.task()
        rows = self.board(user="admin-1", admin=True, extra="&userId=owner-1")
        self.assertEqual(len(rows), 1)
        self.assertFalse(rows[0]["admitted"])
        self.assertTrue(rows[0]["task"]["personalWorkReadOnly"])
        self.assertFalse(rows[0]["task"]["canEditTask"])
        self.assertFalse(TaskDailyCollaborationEntry.objects.exists())
        self.assertEqual(self.call(user="viewer-1", extra="&userId=owner-1")[0], 403)
        self.board()
        TaskItem.objects.filter(pk=task.pk).update(workflow_stage="completed")
        self.assertEqual(len(self.board(user="admin-1", admin=True, extra="&userId=owner-1")), 1)

    def test_daily_scope_ignores_inbox_search_and_pagination(self):
        self.task()
        self.assertEqual(len(self.board(extra="&search=不匹配")), 1)
        _, data = self.call(extra="&before=99999")
        self.assertNotIn("dailyBoard", data["reminders"])
        self.assertEqual(self.board(day="2026-11-15"), [])

    def test_self_assigned_unassigned_and_unrelated_do_not_enter(self):
        task = self.task()
        TaskItem.objects.filter(pk=task.pk).update(created_by_user_id=self.owner)
        self.assertEqual(self.board(), [])
        TaskItem.objects.filter(pk=task.pk).update(assignee_user_id="")
        self.assertEqual(self.board(), [])
        TaskItem.objects.filter(pk=task.pk).update(created_by_user_id="admin-1", assignee_user_id="viewer-1")
        self.assertEqual(self.board(), [])

    def test_frozen_progress_reminder_keeps_daily_entry_after_live_deadline_changes(self):
        task = self.task(due=self.now.date() + timedelta(days=30))
        code, body = self.call()
        self.assertEqual(code, 200, body)
        reminder = body["reminders"]["items"][0]
        self.assertTrue(reminder["requiresProgress"])
        TaskItem.objects.filter(pk=task.pk).update(estimated_completion_date=self.now.date() + timedelta(days=34))
        code, body = self.call()
        self.assertEqual(code, 200, body)
        self.assertEqual([row["task"]["id"] for row in body["reminders"]["dailyBoard"]["items"]], [str(task.pk)])
        frozen = body["reminders"]["items"][0]
        self.assertEqual(frozen["id"], reminder["id"])
        self.assertEqual(frozen["remainingDays"], 30)
        self.assertTrue(frozen["requiresProgress"])
        self.assertTrue(frozen["canRespond"])
