import json
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from .models import AppConfigurationRevision, TaskHistoryLog, TaskItem, TaskWorkspace
from .management.commands.cleanup_cycle_labels import CLEANUP_KEY


class CycleLabelCleanupTests(TestCase):
    def setUp(self):
        self.workspace = TaskWorkspace.objects.create()
        self.task = TaskItem.objects.create(content="周期任务", planning_horizon="long",
            task_labels=["短期", "客户跟进", "长期", "长期合作"], created_by_user_id="me")

    def run_cleanup(self, **kwargs):
        output = StringIO()
        call_command("cleanup_cycle_labels", stdout=output, **kwargs)
        return json.loads(output.getvalue())

    def test_preview_is_read_only_and_apply_preserves_period_and_other_labels(self):
        preview = self.run_cleanup()
        self.assertEqual(preview["taskCount"], 1)
        self.task.refresh_from_db()
        original_version = self.task.version
        self.assertEqual(self.task.task_labels, ["短期", "客户跟进", "长期", "长期合作"])
        self.assertFalse(AppConfigurationRevision.objects.filter(key=CLEANUP_KEY).exists())
        result = self.run_cleanup(apply=True, expected_plan=preview["planDigest"])
        self.assertEqual(result["removedLabelCount"], 2)
        self.task.refresh_from_db()
        self.workspace.refresh_from_db()
        self.assertEqual(self.task.task_labels, ["客户跟进", "长期合作"])
        self.assertEqual(self.task.planning_horizon, "long")
        self.assertEqual(self.task.version, original_version + 1)
        self.assertEqual(self.workspace.revision, 2)
        self.assertEqual(TaskHistoryLog.objects.get(action="cycle_labels_cleaned").details["before"],
            ["短期", "客户跟进", "长期", "长期合作"])

    def test_later_manual_labels_are_preserved_even_if_command_is_repeated(self):
        plan = self.run_cleanup()
        self.run_cleanup(apply=True, expected_plan=plan["planDigest"])
        TaskItem.objects.filter(pk=self.task.pk).update(task_labels=["短期", "长期"])
        self.assertTrue(self.run_cleanup(apply=True)["alreadyApplied"])
        self.task.refresh_from_db()
        self.assertEqual(self.task.task_labels, ["短期", "长期"])

    def test_stale_plan_rejects_without_marking_or_changing_anything(self):
        plan = self.run_cleanup()
        TaskItem.objects.filter(pk=self.task.pk).update(task_labels=["短期", "新标签"])
        with self.assertRaises(CommandError):
            self.run_cleanup(apply=True, expected_plan=plan["planDigest"])
        self.task.refresh_from_db()
        self.assertEqual(self.task.task_labels, ["短期", "新标签"])
        self.assertFalse(AppConfigurationRevision.objects.filter(key=CLEANUP_KEY).exists())

    def test_deleted_tasks_are_cleaned_without_restoring_them(self):
        TaskItem.objects.filter(pk=self.task.pk).update(is_deleted=True)
        plan = self.run_cleanup()
        self.assertEqual(plan["deletedTaskCount"], 1)
        self.run_cleanup(apply=True, expected_plan=plan["planDigest"])
        self.task.refresh_from_db()
        self.assertTrue(self.task.is_deleted)
        self.assertEqual(self.task.task_labels, ["客户跟进", "长期合作"])
