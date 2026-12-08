from datetime import date
from unittest import skipUnless
from concurrent.futures import ThreadPoolExecutor

from django.db import IntegrityError, connection, connections, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from .migration_test_case import IsolatedMigrationTestCase


class DailyArrangementMigrationTests(IsolatedMigrationTestCase):
    def test_schema_upgrade_keeps_the_collection_and_archived_history(self):
        executor = MigrationExecutor(connection)
        old = ("task_management_api", "0068_task_labels")
        new = ("task_management_api", "0069_daily_arrangement_positions")
        executor.migrate([old])
        try:
            apps = executor.loader.project_state([old]).apps
            Version = apps.get_model("task_management_api", "TaskTodoTimelineVersion")
            Cursor = apps.get_model("task_management_api", "TaskTodoTimelineCursor")
            collection = Version.objects.create(owner_user_id="migration-user", effective_date=date.min,
                categories=[{"id": "1", "name": "原合集", "parentId": "", "parentTaskId": "", "sortOrder": 0}], version=7)
            archive = Version.objects.create(owner_user_id="migration-user", effective_date=date(2026, 10, 1),
                categories=[{"id": "2", "name": "旧快照"}], is_archived=True, version=3)
            Cursor.objects.create(owner_user_id="migration-user", started_on=date(2026, 10, 1), rolled_through=date(2026, 10, 20))
            executor = MigrationExecutor(connection)
            executor.migrate([new])
            from .models import TaskTodoTimelineVersion, TaskTodoTimelineCursor
            saved = TaskTodoTimelineVersion.objects.get(pk=collection.pk)
            self.assertEqual(saved.categories, collection.categories)
            self.assertEqual(saved.version, 7)
            self.assertTrue(TaskTodoTimelineVersion.objects.get(pk=archive.pk).is_archived)
            self.assertFalse(TaskTodoTimelineCursor.objects.get(owner_user_id="migration-user").arrangements_enabled)
            TaskTodoTimelineVersion.objects.create(owner_user_id="migration-user", effective_date=date(2026, 11, 7), date_only=True)
            with self.assertRaises(IntegrityError), transaction.atomic():
                TaskTodoTimelineVersion.objects.create(owner_user_id="migration-user", effective_date=date(2026, 11, 7), date_only=True)
        finally:
            MigrationExecutor(connection).migrate([new])


@skipUnless(connection.vendor == "postgresql", "PostgreSQL row-lock verification")
class DailyArrangementConcurrencyTests(TransactionTestCase):
    def test_two_workers_move_the_original_exactly_once(self):
        from . import daily_arrangements, todo_daily, todo_timeline
        from .models import TaskItem, TaskWorkspace
        day, tomorrow = date(2026, 11, 7), date(2026, 11, 8)
        TaskWorkspace.objects.create()
        todo_daily.ensure_current("parallel-user", today=day, enable_daily=True)
        task = TaskItem.objects.create(content="并发顺延", is_task=True, created_by_user_id="parallel-user",
            personal_work_owner_id="parallel-user", workflow_stage="processing")
        rows, state = todo_timeline.state_for_date("parallel-user", day, daily=True)
        state.placements[task.pk] = {"inDay": True, "sortOrder": 0, "isOriginal": True}
        todo_timeline.save_state("parallel-user", day, rows, state, "parallel-user")

        def advance():
            try:
                daily_arrangements.ensure_current("parallel-user", today=tomorrow)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(advance), pool.submit(advance)]
            for future in futures:
                future.result(timeout=20)
        self.assertFalse(todo_timeline.state_for_date("parallel-user", day, daily=True)[1].placements)
        result = todo_timeline.state_for_date("parallel-user", tomorrow, daily=True)[1]
        self.assertEqual(list(result.placements), [task.pk])
        self.assertTrue(result.placements[task.pk]["isOriginal"])
        self.assertEqual(result.revision["baseVersion"], 1)
