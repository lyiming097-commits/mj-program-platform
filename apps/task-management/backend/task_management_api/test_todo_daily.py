"""Midnight is a read-only projection change, never a transfer of structure."""
from datetime import date
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase

from . import todo_daily, todo_timeline
from .models import TaskTodoCategory, TaskTodoTimelineVersion, TaskTodoTimelineCursor, TaskItem


class SharedTreeMidnightTests(TestCase):
    def test_new_user_initializes_once_and_future_dates_do_not_create_records(self):
        owner = "midnight-user"
        category = TaskTodoCategory.objects.create(owner_user_id=owner, name="不按日复制")
        todo_daily.ensure_current(owner, today=date(2026, 10, 20))
        before = list(TaskTodoTimelineVersion.objects.values())
        for day in [date(2026, 10, 19), date(2026, 10, 21), date(2030, 1, 1)]:
            todo_daily.ensure_current(owner, today=day)
            rows, state = todo_timeline.state_for_date(owner, day)
            self.assertEqual([r.pk for r in rows], [category.pk])
        self.assertEqual(before, list(TaskTodoTimelineVersion.objects.values()))
        self.assertEqual(TaskTodoCategory.objects.count(), 1)
        self.assertEqual(TaskItem.objects.count(), 0)
        self.assertFalse(TaskTodoTimelineCursor.objects.exists())

    def test_legacy_worker_only_touches_heartbeat_even_with_stale_cursors(self):
        TaskTodoTimelineCursor.objects.create(owner_user_id="legacy", started_on=date(2026, 10, 1),
                                              rolled_through=date(2026, 10, 1))
        before = list(TaskTodoTimelineCursor.objects.values())
        with patch("task_management_api.management.commands.rollover_todo_timeline.HEARTBEAT") as heartbeat:
            # Check reminders and opted-in cursors, leaving legacy users alone.
            with self.assertNumQueries(2):
                call_command("rollover_todo_timeline", stdout=StringIO())
            heartbeat.touch.assert_called_once()
        self.assertEqual(list(TaskTodoTimelineCursor.objects.values()), before)
        self.assertFalse(TaskTodoTimelineVersion.objects.exists())

    def test_invalid_parent_and_cycle_still_roll_back_shared_mutation(self):
        owner = "cycle-user"
        category = TaskTodoCategory.objects.create(owner_user_id=owner, name="父级")
        todo_daily.ensure_current(owner)
        rows, state = todo_timeline.state_for_date(owner, date(2026, 10, 20))
        rows[0].parent_id = category.pk
        with self.assertRaisesRegex(Exception, "循环"):
            todo_timeline.validate_structure(rows, state)
        self.assertIsNone(todo_timeline.state_for_date(owner, date(2026, 10, 21))[0][0].parent_id)
