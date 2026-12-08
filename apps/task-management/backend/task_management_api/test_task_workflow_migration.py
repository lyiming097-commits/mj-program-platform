from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from .migration_test_case import IsolatedMigrationTestCase


class TaskWorkflowMigrationTests(IsolatedMigrationTestCase):
    migrate_from = ("task_management_api", "0022_alter_taskprocessrecord_action")
    migrate_to = ("task_management_api", "0023_compact_task_workflow_stages")

    def setUp(self):
        super().setUp()
        executor = MigrationExecutor(connection)
        executor.migrate([self.migrate_from])
        old_apps = executor.loader.project_state([self.migrate_from]).apps
        TaskItem = old_apps.get_model("task_management_api", "TaskItem")
        TaskProcessRecord = old_apps.get_model(
            "task_management_api",
            "TaskProcessRecord",
        )

        def create_task(content, workflow_stage):
            return TaskItem.objects.create(
                content=content,
                origin_scope="company",
                origin_user_id="creator-1",
                workflow_stage=workflow_stage,
            )

        def attach_abort_request(task):
            record = TaskProcessRecord.objects.create(
                task_id=task.pk,
                action="abort_requested",
                from_stage="processing",
                to_stage="processing",
                task_version=task.version,
            )
            TaskItem.objects.filter(pk=task.pk).update(
                pending_abandon_record_id=record.pk,
            )
            return record

        initial_pending = create_task("旧初始待确认", "pending_confirmation")
        processing = create_task("旧进行中", "processing")
        completion_pending = create_task("旧完成待确认", "completion_pending")
        completion_history = TaskProcessRecord.objects.create(
            task_id=completion_pending.pk,
            action="completed",
            from_stage="processing",
            to_stage="completion_pending",
            task_version=completion_pending.version,
        )

        active_abort = create_task("有效终止申请", "processing")
        active_abort_record = attach_abort_request(active_abort)
        completed = create_task("已完成残留终止申请", "completed")
        completed_abort_record = attach_abort_request(completed)
        terminated = create_task("已终止残留终止申请", "terminated")
        terminated_abort_record = attach_abort_request(terminated)

        self.task_ids = {
            "initial_pending": initial_pending.pk,
            "processing": processing.pk,
            "completion_pending": completion_pending.pk,
            "active_abort": active_abort.pk,
            "completed": completed.pk,
            "terminated": terminated.pk,
        }
        self.process_record_ids = {
            "completion_history": completion_history.pk,
            "active_abort": active_abort_record.pk,
            "completed_abort": completed_abort_record.pk,
            "terminated_abort": terminated_abort_record.pk,
        }

        executor = MigrationExecutor(connection)
        executor.migrate([self.migrate_to])
        self.apps = executor.loader.project_state([self.migrate_to]).apps

    def test_existing_tasks_are_compacted_without_losing_valid_abort_request(self):
        TaskItem = self.apps.get_model("task_management_api", "TaskItem")
        TaskProcessRecord = self.apps.get_model(
            "task_management_api",
            "TaskProcessRecord",
        )
        tasks = {
            name: TaskItem.objects.get(pk=task_id)
            for name, task_id in self.task_ids.items()
        }

        self.assertEqual(tasks["initial_pending"].workflow_stage, "processing")
        self.assertEqual(tasks["initial_pending"].pending_action, "")
        self.assertIsNone(tasks["initial_pending"].pending_abandon_record_id)

        self.assertEqual(tasks["processing"].workflow_stage, "processing")
        self.assertEqual(tasks["processing"].pending_action, "")
        self.assertIsNone(tasks["processing"].pending_abandon_record_id)

        self.assertEqual(
            tasks["completion_pending"].workflow_stage,
            "pending_confirmation",
        )
        self.assertEqual(tasks["completion_pending"].pending_action, "complete")
        self.assertIsNone(tasks["completion_pending"].pending_abandon_record_id)

        self.assertEqual(tasks["active_abort"].workflow_stage, "pending_confirmation")
        self.assertEqual(tasks["active_abort"].pending_action, "terminate")
        self.assertEqual(
            tasks["active_abort"].pending_abandon_record_id,
            self.process_record_ids["active_abort"],
        )

        for name in ("completed", "terminated"):
            self.assertEqual(tasks[name].workflow_stage, name)
            self.assertEqual(tasks[name].pending_action, "")
            self.assertIsNone(tasks[name].pending_abandon_record_id)

        self.assertEqual(
            TaskProcessRecord.objects.filter(
                pk__in=self.process_record_ids.values(),
            ).count(),
            len(self.process_record_ids),
        )
        completion_history = TaskProcessRecord.objects.get(
            pk=self.process_record_ids["completion_history"],
        )
        self.assertEqual(completion_history.from_stage, "processing")
        self.assertEqual(completion_history.to_stage, "completion_pending")
        self.assertEqual(
            completion_history.get_to_stage_display(),
            "完成待确认（历史）",
        )

    def test_new_field_defaults_choices_and_database_constraint_match_contract(self):
        TaskItem = self.apps.get_model("task_management_api", "TaskItem")
        TaskProcessRecord = self.apps.get_model(
            "task_management_api",
            "TaskProcessRecord",
        )
        workflow_stage = TaskItem._meta.get_field("workflow_stage")
        pending_action = TaskItem._meta.get_field("pending_action")

        self.assertEqual(workflow_stage.default, "processing")
        self.assertEqual(
            list(workflow_stage.choices),
            [
                ("processing", "进行中"),
                ("pending_confirmation", "待确认"),
                ("completed", "已完成"),
                ("terminated", "已终止"),
            ],
        )
        self.assertEqual(pending_action.default, "")
        self.assertTrue(pending_action.blank)
        self.assertEqual(
            list(pending_action.choices),
            [("complete", "完成确认"), ("terminate", "终止确认")],
        )
        self.assertIn(
            "valid_task_pending_action",
            {constraint.name for constraint in TaskItem._meta.constraints},
        )
        self.assertEqual(
            dict(TaskProcessRecord._meta.get_field("to_stage").choices)[
                "completion_pending"
            ],
            "完成待确认（历史）",
        )

        new_task = TaskItem.objects.create(
            content="迁移后默认任务",
            origin_scope="company",
            origin_user_id="creator-1",
        )
        self.assertEqual(new_task.workflow_stage, "processing")
        self.assertEqual(new_task.pending_action, "")

        with self.assertRaises(IntegrityError), transaction.atomic():
            TaskItem.objects.filter(pk=new_task.pk).update(pending_action="complete")

        with self.assertRaises(IntegrityError), transaction.atomic():
            TaskItem.objects.filter(
                pk=self.task_ids["completion_pending"],
            ).update(pending_action="")
