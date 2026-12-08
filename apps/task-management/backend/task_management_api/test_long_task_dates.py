from datetime import date, datetime, timedelta, timezone as dt_timezone
from unittest.mock import patch

from django.test import TestCase

from . import task_views, task_timeline_periods, tests as helpers
from .models import TaskItem, TaskProcessRecord


class LongTaskDateTests(TestCase):
    def setUp(self):
        self.fixture = helpers.TaskDomainTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.task = self.fixture.make_task("长期日历", assignee_user_id="member-1")
        self.task.start_date = date(2026, 11, 1)
        self.task.planning_horizon = "long"
        self.task.planning_horizon_manual = True
        self.task.save()

    def edit(self, payload, instant):
        with patch("django.utils.timezone.now", return_value=instant):
            response = task_views.task_item(self.fixture.request(
                "patch", f"/tasks/{self.task.pk}", payload), self.task.pk)
        self.assertEqual(response.status_code, 200, response.content)
        self.task.refresh_from_db()
        return self.fixture.payload(response)["item"]

    def test_fill_records_actual_operation_time_and_other_edits_do_not_move_it(self):
        first = datetime(2026, 11, 3, 17, 30, tzinfo=dt_timezone.utc)
        later = datetime(2026, 11, 5, 4, tzinfo=dt_timezone.utc)
        item = self.edit({"estimatedCompletionDate": "2026-11-30"}, first)
        self.assertEqual(item["estimatedCompletionSetAt"], first.isoformat())
        self.assertEqual(self.task.estimated_completion_set_at, first)
        for payload in ({"content": "只改标题"}, {"estimatedCompletionDate": "2026-11-30"},
                        {"estimatedCompletionDate": "2026-12-05"}, {"estimatedCompletionSetAt": later.isoformat()}):
            self.assertEqual(self.edit(payload, later)["estimatedCompletionSetAt"], first.isoformat())
        self.assertEqual(self.edit({"estimatedCompletionDate": None}, later)["estimatedCompletionSetAt"], "")
        self.assertEqual(self.edit({"estimatedCompletionDate": "2026-12-05"}, later)["estimatedCompletionSetAt"], later.isoformat())

    def test_invalidated_deadline_does_not_create_a_reminder(self):
        now = datetime(2026, 11, 3, 4, tzinfo=dt_timezone.utc)
        item = self.edit({"startDate": "2026-12-01", "estimatedCompletionDate": "2026-11-30"}, now)
        self.assertEqual(item["estimatedCompletionDate"], "")
        self.assertEqual(item["estimatedCompletionSetAt"], "")

    def test_conversion_marker_persists_and_reselecting_long_does_not_refresh_it(self):
        first = datetime(2026, 11, 3, 4, tzinfo=dt_timezone.utc)
        later = datetime(2026, 11, 4, 4, tzinfo=dt_timezone.utc)
        self.edit({"planningHorizon": "short"}, first)
        item = self.edit({"planningHorizon": "long"}, first)
        self.assertEqual(item["planningHorizonChangedAt"], first.isoformat())
        self.assertEqual(self.edit({"planningHorizon": "long"}, later)["planningHorizonChangedAt"], first.isoformat())

    def test_creation_records_deadline_set_time_and_restart_preserves_manual_dates(self):
        now = datetime(2026, 11, 3, 4, tzinfo=dt_timezone.utc)
        with patch("django.utils.timezone.now", return_value=now):
            created = TaskItem.objects.create(content="新任务", origin_scope="company", origin_user_id="admin-1",
                created_by_user_id="admin-1", start_date=date(2026, 11, 1), estimated_completion_date=date(2026, 11, 30))
        self.assertEqual(created.estimated_completion_set_at, now)
        self.edit({"estimatedCompletionDate": "2026-11-30"}, now)
        self.task.promised_completion_date = date(2026, 12, 5)
        self.task.workflow_stage = "completed"
        self.task.save(update_fields=["workflow_stage", "promised_completion_date"])
        original_dates = (self.task.start_date, self.task.estimated_completion_date,
            self.task.promised_completion_date, self.task.estimated_completion_set_at)
        response = self.fixture.process_task(self.task, TaskProcessRecord.ACTION_RESTARTED, user_id="member-1")
        self.assertEqual(response.status_code, 201, response.content)
        self.task.refresh_from_db()
        self.assertEqual((self.task.start_date, self.task.estimated_completion_date,
            self.task.promised_completion_date, self.task.estimated_completion_set_at), original_dates)

    def test_deadline_edits_never_change_the_manual_horizon(self):
        instant = datetime(2026, 11, 3, 4, tzinfo=dt_timezone.utc)
        self.task.planning_horizon = "short"
        self.task.save(update_fields=["planning_horizon"])
        item = self.edit({"estimatedCompletionDate": "2026-11-18"}, instant)
        self.assertEqual(item["planningHorizon"], "short")
        self.assertFalse(item["planningHorizonAutoApplied"])
        item = self.edit({"estimatedCompletionDate": "2026-11-19"}, instant)
        self.assertEqual(item["planningHorizon"], "short")
        self.assertFalse(item["planningHorizonAutoApplied"])
        for payload in ({"planningHorizon": "short"}, {"estimatedCompletionDate": None},
                        {"estimatedCompletionDate": "2027-01-01"}, {"content": "不再自动长期"}):
            item = self.edit(payload, instant)
            self.assertEqual(item["planningHorizon"], "short")
            self.assertFalse(item["planningHorizonAutoApplied"])

    def test_old_far_deadline_does_not_reclassify_on_title_or_same_date(self):
        instant = datetime(2026, 11, 3, 4, tzinfo=dt_timezone.utc)
        TaskItem.objects.filter(pk=self.task.pk).update(planning_horizon="short",
            planning_horizon_auto_applied=False, planning_horizon_first_due_checked=True,
            estimated_completion_date=date(2026, 12, 1))
        for payload in ({"content": "只改标题"}, {"estimatedCompletionDate": "2026-12-01"},
                        {"planningHorizon": "short"}):
            item = self.edit(payload, instant)
            self.assertEqual(item["planningHorizon"], "short")
            self.assertFalse(item["planningHorizonAutoApplied"])
        self.assertEqual(self.edit({"estimatedCompletionDate": "2026-12-02"}, instant)["planningHorizon"], "short")

    def test_invalid_and_corrected_deadlines_keep_the_manual_horizon(self):
        instant = datetime(2026, 11, 3, 4, tzinfo=dt_timezone.utc)
        self.task.planning_horizon = "short"
        self.task.save(update_fields=["planning_horizon"])
        item = self.edit({"startDate": "2026-12-01", "estimatedCompletionDate": "2026-11-30"}, instant)
        self.assertFalse(item["planningHorizonAutoApplied"])
        self.assertEqual(item["planningHorizon"], "short")
        self.assertEqual(self.edit({"estimatedCompletionDate": "2026-12-02"}, instant)["planningHorizon"], "short")

    def test_server_long_tasks_keep_the_full_plan_and_independent_terminal_date(self):
        task = self.task
        task.created_at = datetime(2026, 10, 1, 8, tzinfo=dt_timezone.utc)
        task.start_date = date(2026, 10, 1)
        task.planning_horizon_changed_at = datetime(2026, 10, 10, 8, tzinfo=dt_timezone.utc)
        task.estimated_completion_date = date(2026, 12, 1)
        task.estimated_completion_set_at = datetime(2026, 11, 3, 17, 30, tzinfo=dt_timezone.utc)
        days = [date(2026, 11, day) for day in range(1, 31)]
        visible = lambda: [day.day for day in days if task_timeline_periods.visible_on(task, day, today=date(2026, 11, 15))]
        self.assertEqual(visible(), list(range(1, 31)))
        for stage in ("completed", "terminated"):
            task.workflow_stage = stage
            task.ended_at = datetime(2026, 11, 23, 4, tzinfo=dt_timezone.utc)
            self.assertEqual(visible(), list(range(1, 31)))
        task.start_date = date(2026, 12, 1)
        self.assertEqual(visible(), [23], "actual end remains independent of start")

    def test_outgoing_rule_is_owner_specific_and_carried_nodes_are_not_filtered(self):
        task = self.task
        task.created_by_user_id = "admin-1"
        task.created_at = datetime(2026, 11, 3, 4, tzinfo=dt_timezone.utc)
        task.planning_horizon_changed_at = datetime(2026, 11, 4, 4, tzinfo=dt_timezone.utc)
        day = date(2026, 11, 4)
        self.assertFalse(task_timeline_periods.visible_on(task, day, today=day, user_id="admin-1"))
        self.assertTrue(task_timeline_periods.visible_on(task, day, today=day, user_id="member-1"))

    def test_horizon_and_legacy_reminder_metadata_do_not_change_date_visibility(self):
        task = self.task
        task.created_at = datetime(2026, 11, 1, 8, tzinfo=dt_timezone.utc)
        task.planning_horizon_changed_at = datetime(2026, 11, 2, 8, tzinfo=dt_timezone.utc)
        task.estimated_completion_set_at = datetime(2026, 11, 3, 8, tzinfo=dt_timezone.utc)
        today = date(2026, 11, 15)
        days = [date(2026, 11, 1) + timedelta(days=n) for n in range(35)]
        for start, due in ((None, None), (date(2026, 11, 14), None),
                           (None, date(2026, 11, 30)), (date(2026, 11, 14), date(2026, 11, 16)),
                           (date(2026, 11, 20), date(2026, 11, 30))):
            for stage in ("processing", "pending_confirmation", "completed", "terminated"):
                with self.subTest(start=start, due=due, stage=stage):
                    task.start_date, task.estimated_completion_date = start, due
                    task.workflow_stage = stage
                    task.ended_at = datetime(2026, 11, 18, 8, tzinfo=dt_timezone.utc) if stage in {"completed", "terminated"} else None
                    task.planning_horizon = "short"
                    short_days = [d for d in days if task_timeline_periods.visible_on(task, d, today=today)]
                    task.planning_horizon = "long"
                    self.assertEqual(short_days, [d for d in days if task_timeline_periods.visible_on(task, d, today=today)])

    def test_due_only_has_today_and_due_but_no_creation_change_or_countdown_positions(self):
        task = self.task
        task.start_date = None
        task.estimated_completion_date = date(2026, 11, 30)
        task.created_at = datetime(2026, 11, 1, 8, tzinfo=dt_timezone.utc)
        task.planning_horizon_changed_at = datetime(2026, 11, 2, 8, tzinfo=dt_timezone.utc)
        task.estimated_completion_set_at = datetime(2026, 11, 3, 8, tzinfo=dt_timezone.utc)
        self.assertEqual([day for day in range(1, 31) if task_timeline_periods.visible_on(
            task, date(2026, 11, day), today=date(2026, 11, 15))], [15, 30])

    def test_outgoing_creation_exception_is_the_same_for_both_labels(self):
        task = self.task
        task.created_by_user_id = "admin-1"
        task.created_at = datetime(2026, 11, 3, 4, tzinfo=dt_timezone.utc)
        task.start_date = date(2026, 11, 20)
        day = date(2026, 11, 3)
        for horizon in ("short", "long"):
            task.planning_horizon = horizon
            self.assertTrue(task_timeline_periods.visible_on(task, day, today=day, user_id="admin-1"))
            self.assertFalse(task_timeline_periods.visible_on(task, day, today=day, user_id="member-1"))

    def test_unassigned_creator_work_only_appears_on_shanghai_creation_day(self):
        task = self.task
        task.assignees.all().delete()
        task.assignee_user_id = ""
        task.created_by_user_id = "admin-1"
        task.created_at = datetime(2026, 11, 2, 16, 30, tzinfo=dt_timezone.utc)
        days = [date(2026, 11, n) for n in range(2, 8)]
        for horizon in ("short", "long"):
            for start, due in ((None, None), (date(2026, 11, 3), None),
                               (None, date(2026, 11, 6)), (date(2026, 11, 3), date(2026, 11, 6)),
                               (date(2026, 11, 5), date(2026, 11, 6))):
                for stage in ("processing", "pending_confirmation", "completed", "terminated"):
                    with self.subTest(horizon=horizon, start=start, due=due, stage=stage):
                        task.planning_horizon = horizon
                        task.start_date, task.estimated_completion_date = start, due
                        task.workflow_stage = stage
                        task.ended_at = datetime(2026, 11, 5, 4, tzinfo=dt_timezone.utc)
                        for today in (date(2026, 11, 3), date(2026, 11, 4)):
                            self.assertEqual([day for day in days if task_timeline_periods.visible_on(
                                task, day, today=today, user_id="admin-1")], [date(2026, 11, 3)])

    def test_self_assignment_restores_normal_dates_without_changing_task_plan(self):
        task = self.task
        task.assignees.all().delete()
        task.assignee_user_id = ""
        task.created_by_user_id = "admin-1"
        task.created_at = datetime(2026, 11, 3, 4, tzinfo=dt_timezone.utc)
        task.start_date = date(2026, 11, 3)
        task.estimated_completion_date = None
        day = date(2026, 11, 4)
        self.assertFalse(task_timeline_periods.visible_on(task, day, today=day, user_id="admin-1"))
        task.assignee_user_id = "admin-1"
        self.assertTrue(task_timeline_periods.visible_on(task, day, today=day, user_id="admin-1"))
        task.assignees.create(user_id="member-1", user_name="部门成员")
        self.assertFalse(task_timeline_periods.visible_on(task, day, today=day, user_id="admin-1"))
        self.assertTrue(task_timeline_periods.visible_on(task, day, today=day, user_id="member-1"))
        task.assignees.all().update(user_id="admin-1", user_name="本人")
        self.assertTrue(task_timeline_periods.visible_on(task, day, today=day, user_id="admin-1"))
        self.assertEqual(task.start_date, date(2026, 11, 3))
        self.assertIsNone(task.estimated_completion_date)

    def test_legacy_auto_flags_are_inert_and_existing_labels_are_preserved(self):
        instant = datetime(2026, 11, 3, 4, tzinfo=dt_timezone.utc)
        for horizon in ("short", "long"):
            for used in (False, True):
                TaskItem.objects.filter(pk=self.task.pk).update(planning_horizon=horizon,
                    planning_horizon_auto_applied=used, planning_horizon_first_due_checked=used,
                    estimated_completion_date=None)
                self.task.refresh_from_db()
                for due in ("2027-12-01", None, "2028-01-01"):
                    item = self.edit({"estimatedCompletionDate": due}, instant)
                    self.assertEqual(item["planningHorizon"], horizon)
                    self.assertEqual(item["planningHorizonAutoApplied"], used)
                    self.assertEqual(item["planningHorizonFirstDueChecked"], used)

    def test_independent_copy_resets_horizon_and_dates_even_with_a_far_deadline(self):
        self.task.estimated_completion_date = date(2099, 12, 31)
        request = self.fixture.request("post", "/tree-nodes/batch-transfer", {})
        for horizon in ("short", "long"):
            self.task.planning_horizon = horizon
            self.task.save()
            original = TaskItem.objects.filter(pk=self.task.pk).values().get()
            copied = TaskItem.objects.get(pk=task_views._independent_task_copy(self.task, request, []))
            self.assertNotEqual(copied.pk, self.task.pk)
            self.assertEqual(copied.planning_horizon, "short")
            self.assertIsNone(copied.start_date)
            self.assertIsNone(copied.estimated_completion_date)
            self.assertEqual(copied.assignee_user_id, "")
            self.assertEqual(task_views._task_workflow_state(copied), "unassigned")
            self.assertFalse(copied.planning_horizon_auto_applied)
            self.assertEqual(original, TaskItem.objects.filter(pk=self.task.pk).values().get())
