from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from .migration_test_case import IsolatedMigrationTestCase


class CompletionConfirmationMigrationTests(IsolatedMigrationTestCase):
    previous = ("task_management_api", "0039_empty_estimated_completion_default")
    target = ("task_management_api", "0040_default_no_completion_confirmation")

    def test_existing_settings_change_once_without_altering_states_or_shared_positions(self):
        executor = MigrationExecutor(connection)
        executor.migrate([self.previous])
        old = executor.loader.project_state([self.previous]).apps
        Item = old.get_model("task_management_api", "TaskItem")
        Node = old.get_model("task_management_api", "TaskTreeNode")
        Workspace = old.get_model("task_management_api", "TaskWorkspace")
        workspace = Workspace.objects.create(key="default", revision=12)
        tasks = [Item.objects.create(
            content="长标题" * 100, origin_scope="company", origin_user_id="creator",
            workflow_stage=stage, pending_action=pending, version=4,
        ) for stage, pending in [
            ("processing", ""), ("pending_confirmation", "complete"),
            ("pending_confirmation", "terminate"), ("completed", ""), ("terminated", ""),
        ]]
        label = Item.objects.create(content="标签", is_task=False, workflow_stage="", start_date=None, origin_scope="company", origin_user_id="creator")
        already_off = Item.objects.create(content="原本无需确认", origin_scope="company", origin_user_id="creator", completion_confirmation_required=False)
        first = Node.objects.create(task=tasks[0], tree_scope="company", sort_order=3)
        Node.objects.create(task=tasks[0], tree_scope="company", sort_order=7)
        Node.objects.create(task=tasks[1], tree_scope="company", parent_node=first, sort_order=2)
        positions = list(Node.objects.values_list("id", "task_id", "parent_node_id", "sort_order"))

        executor = MigrationExecutor(connection)
        executor.migrate([self.target])
        current = executor.loader.project_state([self.target]).apps
        Item = current.get_model("task_management_api", "TaskItem")
        History = current.get_model("task_management_api", "TaskHistoryLog")
        for previous in tasks:
            task = Item.objects.get(pk=previous.pk)
            self.assertFalse(task.completion_confirmation_required)
            self.assertEqual(task.version, 5)
            self.assertEqual((task.workflow_stage, task.pending_action), (previous.workflow_stage, previous.pending_action))
        self.assertFalse(Item.objects.get(pk=label.pk).completion_confirmation_required)
        self.assertEqual(Item.objects.get(pk=already_off.pk).version, 1)
        self.assertEqual(History.objects.filter(action="completion_confirmation_migrated").count(), len(tasks))
        self.assertTrue(all(len(name) <= 255 for name in History.objects.values_list("target_name", flat=True)))
        workspace.refresh_from_db()
        self.assertEqual(workspace.revision, 13)
        self.assertEqual(list(Node.objects.values_list("id", "task_id", "parent_node_id", "sort_order")), positions)

        # A later deployment must not reapply the one-time update over choices.
        Item.objects.filter(pk=tasks[0].pk).update(completion_confirmation_required=True)
        created = Item.objects.create(content="后续新增", origin_scope="company", origin_user_id="creator")
        self.assertFalse(created.completion_confirmation_required)
        MigrationExecutor(connection).migrate([self.target])
        self.assertTrue(Item.objects.get(pk=tasks[0].pk).completion_confirmation_required)
        self.assertEqual(History.objects.filter(action="completion_confirmation_migrated").count(), len(tasks))
