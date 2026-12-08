from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class ReportingDepartmentMigrationTests(TransactionTestCase):
    def test_existing_processing_history_is_preserved_as_unknown_scope(self):
        old = [("task_management_api", "0092_task_archival_state")]
        current = [("task_management_api", "0093_process_reporting_department")]
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(current))
        executor = MigrationExecutor(connection)
        executor.migrate(old)
        apps = executor.loader.project_state(old).apps
        task = apps.get_model("task_management_api", "TaskItem").objects.create(content="历史任务")
        record = apps.get_model("task_management_api", "TaskProcessRecord").objects.create(
            task=task, action="progress", from_stage="processing", to_stage="processing",
            content_html="<p>原始处理意见</p>", content_text="原始处理意见", user_id="receiver",
            actor_user_id="operator", task_version=3)
        before = {key: value for key, value in record.__dict__.items() if not key.startswith("_")}
        executor = MigrationExecutor(connection)
        executor.migrate(current)
        apps = executor.loader.project_state(current).apps
        preserved = apps.get_model("task_management_api", "TaskProcessRecord").objects.get(pk=record.pk)
        self.assertIsNone(preserved.reporting_department_id)
        for key, value in before.items():
            self.assertEqual(getattr(preserved, key), value, key)
