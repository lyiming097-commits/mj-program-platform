from datetime import date, datetime, timezone as datetime_timezone

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from .migration_test_case import IsolatedMigrationTestCase


class TaskDateMigrationTests(IsolatedMigrationTestCase):
    migrate_from = ("task_management_api", "0019_taskitem_estimated_completion_date")
    migrate_to = ("task_management_api", "0020_merge_task_completion_dates")

    def setUp(self):
        super().setUp()
        executor = MigrationExecutor(connection)
        executor.migrate([self.migrate_from])
        old_apps = executor.loader.project_state([self.migrate_from]).apps
        TaskItem = old_apps.get_model("task_management_api", "TaskItem")

        created_at = datetime(2026, 9, 1, 16, 30, tzinfo=datetime_timezone.utc)
        legacy_due = TaskItem.objects.create(
            content="承接旧要求日期",
            origin_scope="company",
            origin_user_id="creator-1",
            due_date=date(2026, 10, 5),
        )
        existing_estimate = TaskItem.objects.create(
            content="保留已有预计日期",
            origin_scope="company",
            origin_user_id="creator-1",
            due_date=date(2026, 10, 6),
            estimated_completion_date=date(2026, 10, 12),
        )
        creation_fallback = TaskItem.objects.create(
            content="使用创建日期",
            origin_scope="company",
            origin_user_id="creator-1",
        )
        TaskItem.objects.filter(
            pk__in=[legacy_due.pk, existing_estimate.pk, creation_fallback.pk],
        ).update(created_at=created_at)
        self.task_ids = {
            "legacy": legacy_due.pk,
            "estimated": existing_estimate.pk,
            "created": creation_fallback.pk,
        }

        executor = MigrationExecutor(connection)
        executor.migrate([self.migrate_to])
        self.apps = executor.loader.project_state([self.migrate_to]).apps

    def test_dates_are_merged_and_backfilled_without_overwriting_estimate(self):
        TaskItem = self.apps.get_model("task_management_api", "TaskItem")
        tasks = {
            task.pk: task
            for task in TaskItem.objects.filter(pk__in=self.task_ids.values())
        }
        created_local_date = date(2026, 9, 2)

        self.assertEqual(tasks[self.task_ids["legacy"]].start_date, created_local_date)
        self.assertEqual(
            tasks[self.task_ids["legacy"]].estimated_completion_date,
            date(2026, 10, 5),
        )
        self.assertEqual(
            tasks[self.task_ids["estimated"]].estimated_completion_date,
            date(2026, 10, 12),
        )
        self.assertEqual(tasks[self.task_ids["created"]].start_date, created_local_date)
        self.assertEqual(
            tasks[self.task_ids["created"]].estimated_completion_date,
            created_local_date,
        )
        self.assertNotIn(
            "due_date",
            {field.name for field in TaskItem._meta.get_fields()},
        )
