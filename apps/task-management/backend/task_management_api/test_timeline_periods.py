from datetime import date, datetime, timezone
from importlib import import_module
from types import SimpleNamespace
from unittest.mock import patch

from django.apps import apps
from django.db import connection
from django.test import TestCase

from . import tests as helpers, task_timeline_periods as periods, task_views, todo_daily
from .models import TaskProcessRecord, TaskItem


class TimelinePeriodsTests(TestCase):
    def setUp(self):
        self.fixture = helpers.TaskDomainTests()
        self.fixture.setUp()
        self.task = self.fixture.make_task("周二完成周五重启", assignee_user_id="member-1")
        self.task.start_date = date(2026, 10, 5)
        self.task.workflow_stage = "completed"
        self.task.estimated_completion_date = date(2026, 10, 6)
        self.task.save()
        self.event("completed", "processing", "completed", 6)

    def event(self, action, before, after, day):
        record = TaskProcessRecord.objects.create(task=self.task, action=action, from_stage=before, to_stage=after, task_version=self.task.version)
        TaskProcessRecord.objects.filter(pk=record.pk).update(created_at=datetime(2026, 10, day, 4, tzinfo=timezone.utc))
        self.task.ended_at = datetime(2026, 10, day, 4, tzinfo=timezone.utc) if after in periods.TERMINAL_STAGES else None
        TaskItem.objects.filter(pk=self.task.pk).update(ended_at=self.task.ended_at)

    def test_restart_preserves_dates_and_audit_history(self):
        with patch("django.utils.timezone.localdate", return_value=date(2026, 10, 9)):
            response = self.fixture.process_task(self.task, TaskProcessRecord.ACTION_RESTARTED, user_id="member-1")
        self.assertEqual(response.status_code, 201, response.content)
        self.task.refresh_from_db()
        self.assertEqual(self.task.start_date, date(2026, 10, 5))
        self.assertEqual(self.task.estimated_completion_date, date(2026, 10, 6))
        self.assertEqual(self.task.workflow_stage, "processing")
        self.assertTrue(periods.visible_on(self.task, date(2026, 10, 6)))
        self.assertFalse(periods.visible_on(self.task, date(2026, 10, 7)))
        self.assertFalse(periods.visible_on(self.task, date(2026, 10, 8)))
        self.assertTrue(periods.visible_on(self.task, date(2026, 10, 9), today=date(2026, 10, 9)))
        self.assertFalse(periods.visible_on(self.task, date(2026, 10, 9), today=date(2026, 10, 10)))
        self.assertTrue(periods.visible_on(self.task, date(2026, 10, 5)))
        self.assertEqual(self.task.timeline_history[0]["estimatedCompletionDate"], "2026-10-06")
        self.assertEqual(self.task.timeline_history[0]["supersededDate"], "2026-10-09")
        self.assertEqual(self.fixture.payload(response)["task"]["timelinePeriods"][0]["workflowStage"], "completed")

    def test_migration_recovers_multiple_completed_and_restarted_periods(self):
        self.event("restarted", "completed", "processing", 9)
        self.event("completed", "processing", "completed", 10)
        self.event("restarted", "completed", "processing", 12)
        TaskItem.objects.filter(pk=self.task.pk).update(workflow_stage="processing")
        migrate = import_module("task_management_api.migrations.0052_task_timeline_history")
        migrate.preserve_restarted_periods(apps, SimpleNamespace(connection=connection))
        self.task.refresh_from_db()
        self.assertEqual(self.task.start_date, date(2026, 10, 12))
        self.assertEqual([(p["startDate"], p["endDate"]) for p in self.task.timeline_history],
            [("2026-10-05", "2026-10-06"), ("2026-10-09", "2026-10-10")])
        self.assertFalse(periods.visible_on(self.task, date(2026, 10, 11)))

    def test_unfinished_work_rolls_forward_across_calendar_boundaries(self):
        for previous, today in [
            (date(2026, 10, 12), date(2026, 10, 13)),
            (date(2026, 10, 18), date(2026, 10, 19)),
            (date(2026, 10, 31), date(2026, 11, 1)),
            (date(2026, 12, 31), date(2027, 1, 1)),
        ]:
            for stage in ["processing", "pending_confirmation"]:
                with self.subTest(previous=previous, today=today, stage=stage):
                    self.task.start_date, self.task.workflow_stage = previous, stage
                    self.task.estimated_completion_date = previous
                    self.assertTrue(periods.visible_on(self.task, previous, today=previous))
                    self.assertTrue(periods.visible_on(self.task, previous, today=today))
                    self.assertTrue(periods.visible_on(self.task, today, today=today))

    def test_finished_rounds_keep_planned_dates_and_their_final_days(self):
        for stage in ["completed", "terminated"]:
            self.task.workflow_stage = stage
            self.task.ended_at = datetime(2026, 10, 6, 4, tzinfo=timezone.utc)
            for current in [date(2026, 10, 6), date(2026, 10, 13)]:
                self.assertTrue(periods.visible_on(self.task, date(2026, 10, 5), today=current))
                self.assertTrue(periods.visible_on(self.task, date(2026, 10, 6), today=current))
                self.assertFalse(periods.visible_on(self.task, date(2026, 10, 7), today=current))

    def test_future_work_starts_on_scheduled_date_and_early_finish_adds_its_actual_day(self):
        current, planned = date(2026, 10, 13), date(2026, 10, 16)
        self.task.start_date, self.task.workflow_stage = planned, "processing"
        self.task.estimated_completion_date = planned
        self.assertFalse(periods.visible_on(self.task, current, today=current))
        self.assertTrue(periods.visible_on(self.task, planned, today=current))
        for stage in ["completed", "terminated"]:
            self.task.workflow_stage = stage
            self.task.ended_at = datetime(2026, 10, 13, 4, tzinfo=timezone.utc)
            self.assertTrue(periods.visible_on(self.task, current, today=current))
            self.assertTrue(periods.visible_on(self.task, planned, today=current))

    def test_only_the_overdue_position_moves_and_completion_freezes_it(self):
        self.task.start_date = date(2026, 10, 13)
        self.task.estimated_completion_date = date(2026, 10, 14)
        self.task.workflow_stage = "processing"
        days = [date(2026, 10, day) for day in range(12, 19)]
        for today_day, expected in [(12, [13, 14]), (15, [13, 14, 15]), (16, [13, 14, 16])]:
            with self.subTest(today=today_day):
                self.assertEqual([day.day for day in days if periods.visible_on(
                    self.task, day, today=date(2026, 10, today_day))], expected)
        self.task.workflow_stage = "completed"
        self.task.ended_at = datetime(2026, 10, 16, 4, tzinfo=timezone.utc)
        self.assertEqual([day.day for day in days if periods.visible_on(
            self.task, day, today=date(2026, 10, 18))], [13, 14, 16])

    def test_missing_dates_use_only_the_available_date_never_creation_date(self):
        for start, estimated in [(date(2026, 10, 15), None), (None, date(2026, 10, 15)), (None, None)]:
            for stage in ["processing", "pending_confirmation", "completed", "terminated"]:
                with self.subTest(start=start, estimated=estimated, stage=stage):
                    self.task.start_date, self.task.estimated_completion_date = start, estimated
                    self.task.workflow_stage = stage
                    self.task.ended_at = datetime(2026, 10, 17, 4, tzinfo=timezone.utc)
                    for today_day in [14, 18]:
                        expected = [15] if start or estimated else []
                        if stage in periods.TERMINAL_STAGES:
                            expected.append(17)
                        elif not start or today_day >= start.day:
                            expected.append(today_day)
                        self.assertEqual([day for day in range(12, 20) if periods.visible_on(
                            self.task, date(2026, 10, day), today=date(2026, 10, today_day))], sorted(set(expected)))

    def test_fourteenth_through_sixteenth_plan_then_eighteenth_finish_removes_seventeenth(self):
        self.task.start_date = date(2026, 10, 14)
        self.task.estimated_completion_date = date(2026, 10, 16)
        self.task.workflow_stage = "processing"
        visible = lambda today: [day for day in range(13, 20) if periods.visible_on(
            self.task, date(2026, 10, day), today=today)]
        self.assertEqual(visible(date(2026, 10, 17)), [14, 15, 16, 17])
        for stage in ["completed", "terminated"]:
            self.task.workflow_stage = stage
            self.task.ended_at = datetime(2026, 10, 18, 4, tzinfo=timezone.utc)
            self.assertEqual(visible(date(2026, 10, 18)), [14, 15, 16, 18])
            self.assertEqual(visible(date(2026, 10, 19)), [14, 15, 16, 18])

    def test_restarted_round_retains_planned_dates_without_filling_gaps(self):
        self.task.ended_at = datetime(2026, 10, 6, 4, tzinfo=timezone.utc)
        with patch("django.utils.timezone.localdate", return_value=date(2026, 10, 9)):
            periods.restart(self.task)
        self.task.workflow_stage = "processing"
        self.assertEqual([day for day in range(5, 14) if periods.visible_on(
            self.task, date(2026, 10, day), today=date(2026, 10, 12))], [5, 6, 12])

    def test_restart_supersedes_unexpired_plan_but_preserves_earlier_history(self):
        self.task.start_date = date(2026, 10, 12)
        self.task.estimated_completion_date = date(2026, 10, 16)
        self.task.ended_at = datetime(2026, 10, 14, 5, tzinfo=timezone.utc)
        with patch("django.utils.timezone.localdate", return_value=date(2026, 10, 14)):
            periods.restart(self.task)
        self.task.workflow_stage = "processing"
        expected = [12, 13, 14, 15, 16]
        self.assertEqual([day for day in range(12, 18) if periods.visible_on(
            self.task, date(2026, 10, day), today=date(2026, 10, 14))], expected)
        self.assertFalse(periods.period_visible_on(periods.periods(self.task)[0], "2026-10-14", "2026-10-14"))
        self.assertTrue(periods.visible_on(self.task, date(2026, 10, 15), today=date(2026, 10, 15)),
            "the required plan remains available after workflow restart")
        self.assertEqual(self.task.timeline_history[0]["estimatedCompletionDate"], "2026-10-16")

    def test_legacy_history_uses_actual_restart_date_even_after_rescheduling(self):
        self.task.timeline_history = [{"startDate": "2026-10-12", "estimatedCompletionDate": "2026-10-16",
            "endDate": "2026-10-14", "workflowStage": "completed"}]
        self.task.workflow_stage = "processing"
        self.task.start_date = date(2026, 10, 17)
        self.task.estimated_completion_date = None
        self.task.save()
        self.event("restarted", "completed", "processing", 14)
        loaded = task_views._task_queryset().get(pk=self.task.pk)
        with self.assertNumQueries(0):
            rows = periods.periods(loaded)
        self.assertEqual(rows[0]["supersededDate"], "2026-10-14")
        self.assertEqual([day for day in range(12, 18) if periods.visible_on(
            loaded, date(2026, 10, day), today=date(2026, 10, 14))], [17])
        self.task.refresh_from_db()
        self.assertNotIn("supersededDate", self.task.timeline_history[0], "reading must not rewrite historical data")

    def test_multiple_restarts_keep_independent_boundaries_when_dates_are_cleared(self):
        self.task.timeline_history = [
            {"startDate": "2026-10-05", "estimatedCompletionDate": "2026-10-20", "endDate": "2026-10-06",
             "workflowStage": "completed", "supersededDate": "2026-10-09"},
            {"startDate": "2026-10-09", "estimatedCompletionDate": "2026-10-25", "endDate": "2026-10-10",
             "workflowStage": "terminated", "supersededDate": "2026-10-12"},
        ]
        self.task.workflow_stage = "processing"
        self.task.start_date = self.task.estimated_completion_date = None
        self.assertEqual([day for day in range(5, 27) if periods.visible_on(
            self.task, date(2026, 10, day), today=date(2026, 10, 14))], [14])
        self.assertTrue(todo_daily.unfinished_at_boundary(self.task, date(2026, 10, 13), date(2026, 10, 14)))
