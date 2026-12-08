from datetime import date
from unittest.mock import patch

from django.test import TestCase

from scripts.clear_company_person_assignees_20261123 import ACTOR, build_plan, run, snapshot
from .models import TaskAssignee, TaskHistoryLog, TaskItem, TaskMindMapDocument, TaskWorkspace
from .task_acceptance import acceptance_state


class CompanyOwnerCleanupTests(TestCase):
    def setUp(self):
        self.workspace = TaskWorkspace.objects.create()
        self.company = TaskMindMapDocument.objects.create(key="company", scope="company", kind="tree",
            document={"nodes": [{"id": "root", "type": "text", "text": "公司", "parentId": ""}]})

    def task(self, stage="processing", **extra):
        task = TaskItem.objects.create(content="历史个人来源", source_scope="person", created_by_user_id="sender",
            assignee_user_id="owner", assignee_user_name="原负责人", start_date=date(2026, 11, 1),
            estimated_completion_date=date(2026, 12, 1), workflow_stage=stage,
            original_document=self.company, original_document_node_id=stage, **extra)
        TaskAssignee.objects.create(task=task, user_id="owner", user_name="原负责人")
        TaskItem.objects.filter(pk=task.pk).update(acceptance_state="accepted")
        self.company.document["nodes"].append({"id": stage, "type": "task", "taskId": str(task.pk), "parentId": "root"})
        self.company.save(update_fields=["document"])
        task.refresh_from_db()
        return task

    def test_originals_are_cleared_and_terminal_dates_structure_source_are_preserved(self):
        tasks = [self.task(stage) for stage in ("processing", "completed", "terminated")]
        before = [snapshot(task) for task in tasks]
        document = self.company.document
        result = run(expected_digest=run()["digest"])
        self.assertEqual(result["changed"], 3)
        allowed = {"assignee_user_id", "assignee_user_name", "acceptance_state", "accepted_at", "accepted_by_user_id",
            "accepted_by_name", "version", "actor_user_id", "updated_at"}
        for task, old in zip(tasks, before):
            task.refresh_from_db()
            self.assertEqual(acceptance_state(task), "unassigned")
            self.assertEqual(task.version, old["version"] + 1)
            self.assertEqual({k: v for k, v in snapshot(task).items() if k not in allowed},
                {k: v for k, v in old.items() if k not in allowed})
        self.company.refresh_from_db()
        self.assertEqual(self.company.document, document)
        self.assertEqual(TaskHistoryLog.objects.filter(actor_user_id=ACTOR).count(), 3)
        self.assertEqual(run(expected_digest=run()["digest"])["changed"], 0)

    def test_company_reference_does_not_clear_personal_original(self):
        task = self.task()
        personal = TaskMindMapDocument.objects.create(key="collection:owner", kind="collection", scope="person")
        TaskItem.objects.filter(pk=task.pk).update(original_document=personal)
        self.company.document["nodes"][-1]["type"] = "reference"
        self.company.save(update_fields=["document"])
        self.assertEqual(build_plan()["changes"], [])

    def test_stale_plan_refuses_all_writes(self):
        task = self.task()
        digest = run()["digest"]
        TaskItem.objects.filter(pk=task.pk).update(version=task.version + 1)
        with self.assertRaisesRegex(RuntimeError, "Data changed"):
            run(expected_digest=digest)
        self.assertTrue(TaskAssignee.objects.filter(task=task).exists())
        self.assertFalse(TaskHistoryLog.objects.exists())

    def test_audit_failure_rolls_back_assignment_and_revision(self):
        task = self.task()
        digest = run()["digest"]
        with patch.object(TaskHistoryLog.objects, "create", side_effect=RuntimeError("audit unavailable")):
            with self.assertRaisesRegex(RuntimeError, "audit unavailable"):
                run(expected_digest=digest)
        task.refresh_from_db()
        self.workspace.refresh_from_db()
        self.assertEqual(task.assignee_user_id, "owner")
        self.assertEqual(self.workspace.revision, 1)
        self.assertTrue(task.assignees.exists())
