from copy import deepcopy
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from scripts import backfill_acceptance_collections as repair
from . import task_document as graph
from .models import TaskAssignee, TaskHistoryLog, TaskItem, TaskMindMapDocument, TaskMindMapOperation
from .test_task_document_safety import DocumentFixture


class AcceptanceCollectionBackfillTests(DocumentFixture, TestCase):
    def assigned(self):
        task, _ = self.task()
        TaskItem.objects.filter(pk=task.pk).update(assignee_user_id="stale", acceptance_state="accepted")
        TaskAssignee.objects.create(task=task, user_id="other", user_name="other")
        return task

    def test_backfill_uses_canonical_owner_and_only_appends_missing_collection(self):
        task = self.assigned()
        daily = TaskMindMapDocument.objects.create(key="daily:other", scope="person", kind="daily",
            owner_user_id="other", effective_date=timezone.localdate(), document=graph.insert(graph.new_document(),
                [{"id": "ref", "parentId": "", "type": "reference", "taskId": str(task.pk)}], target_id="root"))
        before_task = list(TaskItem.objects.values())
        before_daily = deepcopy(daily.document)
        plan = repair.run()
        self.assertEqual([(row["taskId"], row["ownerUserId"]) for row in plan["missing"]], [(str(task.pk), "other")])
        result = repair.run(expected_digest=plan["digest"])
        self.assertEqual(result["changed"], 1)
        self.assertEqual(list(TaskItem.objects.values()), before_task)
        daily.refresh_from_db()
        self.assertEqual(daily.document, before_daily)
        self.assertFalse(TaskMindMapDocument.objects.filter(owner_user_id="stale").exists())
        self.assertEqual(repair.run()["missing"], [])
        self.assertEqual(repair.run(expected_digest=repair.run()["digest"])["changed"], 0)
        self.assertEqual(TaskHistoryLog.objects.filter(action="acceptance_collection_backfilled").count(), 1)

    def test_existing_arrangements_and_orphan_tasks_are_not_recreated(self):
        task = self.assigned()
        document = TaskMindMapDocument.objects.create(key="collection:other", scope="person", kind="collection",
            owner_user_id="other", document=graph.insert(graph.new_document(), [
                {"id": "folder", "parentId": "", "type": "text", "text": "整理"},
                {"id": "ref", "parentId": "folder", "type": "reference", "taskId": str(task.pk)}], target_id="root"))
        orphan = TaskItem.objects.create(content="无本体", assignee_user_id="other")
        TaskItem.objects.filter(pk=orphan.pk).update(acceptance_state="accepted")
        before = deepcopy(document.document)
        plan = repair.run()
        self.assertEqual(plan["missing"], [])
        self.assertIn({"taskId": str(orphan.pk), "reason": "original_unavailable"}, plan["skipped"])
        repair.run(expected_digest=plan["digest"])
        document.refresh_from_db()
        self.assertEqual(document.document, before)

    def test_stale_plan_and_audit_failure_leave_no_partial_writes(self):
        task = self.assigned()
        plan = repair.run()
        TaskItem.objects.filter(pk=task.pk).update(version=9)
        with self.assertRaisesRegex(RuntimeError, "Data changed"):
            repair.run(expected_digest=plan["digest"])
        plan = repair.run()
        before = list(TaskMindMapDocument.objects.values())
        receipts = TaskMindMapOperation.objects.count()
        with patch.object(TaskHistoryLog.objects, "create", side_effect=RuntimeError("audit failed")):
            with self.assertRaisesRegex(RuntimeError, "audit failed"):
                repair.run(expected_digest=plan["digest"])
        self.assertEqual(list(TaskMindMapDocument.objects.values()), before)
        self.assertEqual(TaskMindMapOperation.objects.count(), receipts)
