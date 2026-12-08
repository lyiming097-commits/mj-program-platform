"""Safety checks for the explicitly approved legacy document conversion."""
from datetime import date

from django.test import TestCase

from . import task_document as graph
from .models import (TaskItem, TaskMindMapDocument, TaskPersonalArchive, TaskTodoTimelineVersion,
    TaskTreeNode, TaskWorkspace)
from .task_document_migration import apply_plan, build_plan


class TaskDocumentOrphanMigrationTests(TestCase):
    def setUp(self):
        self.workspace = TaskWorkspace.objects.create(key="default", owner_user_id="me")

    def orphan(self):
        task = TaskItem.objects.create(content="保留历史标题", created_by_user_id="me", origin_scope="company")
        original = TaskTreeNode.objects.create(task=task, tree_scope="company")
        original.is_deleted = True
        original.save(update_fields=["is_deleted"])
        reference = TaskTreeNode.objects.create(task=task, tree_scope="person", tree_user_id="me")
        child = TaskItem.objects.create(content="仍有效的下级任务", created_by_user_id="me", origin_scope="person")
        child_node = TaskTreeNode.objects.create(task=child, tree_scope="person", tree_user_id="me",
            parent_node=reference)
        return task, reference, child, child_node

    def test_orphan_references_become_text_without_restoring_original_or_losing_children(self):
        task, reference, child, child_node = self.orphan()
        TaskTodoTimelineVersion.objects.create(owner_user_id="me", effective_date=date(2026, 11, 18),
            date_only=True, categories=[
                {"id": "ref", "contentTaskId": str(task.pk), "name": "旧引用标题", "displayType": "task"},
                {"id": "note", "parentId": "ref", "name": "保留日期下级笔记"},
            ])
        archive = TaskPersonalArchive.objects.create(owner_user_id="me", records=[
            {"id": "snapshot", "taskId": str(task.pk), "snapshot": {"content": "过去完成的内容"}},
        ])
        before = TaskItem.objects.values().get(pk=task.pk)
        plan = build_plan(orphan_policy="text")
        self.assertEqual(plan["problems"], [])
        self.assertEqual(plan["orphanTaskIds"], [str(task.pk)])
        apply_plan(plan["fingerprint"], activate=True, orphan_policy="text")
        task.refresh_from_db()
        child.refresh_from_db()
        archive.refresh_from_db()
        after = TaskItem.objects.values().get(pk=task.pk)
        self.assertEqual({**before, "is_deleted": True}, after)
        self.assertIsNone(task.original_document_id)
        self.assertFalse(child.is_deleted)
        collection = TaskMindMapDocument.objects.get(key="collection:me")
        rows = graph.index(collection.document)
        self.assertEqual(rows[str(reference.pk)]["type"], "text")
        self.assertEqual(rows[str(reference.pk)]["text"], task.content)
        self.assertNotIn("taskId", rows[str(reference.pk)])
        self.assertEqual(rows[str(child_node.pk)]["parentId"], str(reference.pk))
        self.assertEqual(child.original_document_id, collection.pk)
        day = TaskMindMapDocument.objects.get(key="daily:me:2026-11-18")
        rows = graph.index(day.document)
        self.assertEqual(rows["c:ref"]["text"], task.content)
        self.assertEqual(rows["c:note"]["parentId"], "c:ref")
        self.assertEqual(archive.records[0]["snapshot"]["content"], "过去完成的内容")
        self.assertFalse(TaskTreeNode.objects.filter(is_deleted=False).exists())

    def test_default_policy_blocks_and_changes_nothing(self):
        task, reference, _, _ = self.orphan()
        plan = build_plan()
        self.assertTrue(plan["problems"])
        with self.assertRaises(graph.DocumentError):
            apply_plan(plan["fingerprint"], activate=True)
        task.refresh_from_db()
        reference.refresh_from_db()
        self.assertFalse(task.is_deleted)
        self.assertFalse(reference.is_deleted)
        self.assertFalse(TaskMindMapDocument.objects.exists())

    def test_policy_and_content_changes_invalidate_preview_fingerprint(self):
        task, _, _, _ = self.orphan()
        plan = build_plan(orphan_policy="text")
        with self.assertRaises(graph.DocumentError):
            apply_plan(plan["fingerprint"], activate=True, orphan_policy="delete")
        TaskItem.objects.filter(pk=task.pk).update(content="迁移预览后修改", version=task.version + 1)
        with self.assertRaises(graph.DocumentError):
            apply_plan(plan["fingerprint"], activate=True, orphan_policy="text")
        self.assertFalse(TaskMindMapDocument.objects.exists())

    def test_conversion_cannot_leave_legacy_and_documents_writable_together(self):
        task, _, _, _ = self.orphan()
        plan = build_plan(orphan_policy="text")
        with self.assertRaises(graph.DocumentError):
            apply_plan(plan["fingerprint"], orphan_policy="text")
        self.workspace.refresh_from_db()
        self.assertEqual(self.workspace.document_storage_version, 0)
        self.assertFalse(TaskMindMapDocument.objects.exists())
        self.assertTrue(TaskTreeNode.objects.filter(task=task, is_deleted=False).exists())

    def test_legacy_label_occurrence_without_display_type_never_references_retired_task(self):
        label = TaskItem.objects.create(content="独立文本标题", is_task=False, workflow_stage="",
            start_date=None, created_by_user_id="me", origin_scope="person")
        TaskTodoTimelineVersion.objects.create(owner_user_id="me", effective_date=date(2026, 11, 18),
            date_only=True, categories=[{"id": "label", "contentTaskId": str(label.pk), "name": "旧缓存标题"}])
        plan = build_plan()
        self.assertEqual(plan["problems"], [])
        apply_plan(plan["fingerprint"], activate=True)
        document = TaskMindMapDocument.objects.get(key="daily:me:2026-11-18")
        self.assertEqual(graph.index(document.document)["c:label"]["type"], "text")
        self.assertEqual(graph.index(document.document)["c:label"]["text"], label.content)
        self.assertEqual(document.task_ids, [])

    def test_deleted_reference_promotes_child_without_deleting_child_content(self):
        task = TaskItem.objects.create(content="已删除的任务", created_by_user_id="me", origin_scope="company",
            is_deleted=True)
        TaskTodoTimelineVersion.objects.create(owner_user_id="me", effective_date=date(2026, 11, 18),
            date_only=True, categories=[{"id": "gone", "contentTaskId": str(task.pk)},
                {"id": "note", "parentId": "gone", "name": "仍保留的笔记"}])
        plan = build_plan()
        self.assertEqual(plan["problems"], [])
        apply_plan(plan["fingerprint"], activate=True)
        document = TaskMindMapDocument.objects.get(key="daily:me:2026-11-18")
        self.assertEqual(set(graph.index(document.document)), {"root", "c:note"})
        self.assertEqual(graph.index(document.document)["c:note"]["parentId"], "root")

    def test_orphan_text_policy_preserves_references_inside_retired_intake(self):
        task, _, child, _ = self.orphan()
        TaskTodoTimelineVersion.objects.create(owner_user_id="me", effective_date=date(1, 1, 1),
            categories=[{"id": "intake", "name": "他人交办我的", "defaultRole": "incoming"},
                {"id": "orphan", "parentId": "intake", "contentTaskId": str(task.pk)},
                {"id": "note", "parentId": "orphan", "name": "必须保留的下级"},
                {"id": "auto", "parentId": "intake", "contentTaskId": str(child.pk)}])
        plan = build_plan(orphan_policy="text")
        self.assertEqual(plan["problems"], [])
        apply_plan(plan["fingerprint"], activate=True, orphan_policy="text")
        document = TaskMindMapDocument.objects.get(key="collection:me")
        rows = graph.index(document.document)
        self.assertEqual(rows["c:orphan"]["type"], "text")
        self.assertEqual(rows["c:orphan"]["parentId"], "c:intake")
        self.assertEqual(rows["c:note"]["parentId"], "c:orphan")
        self.assertNotIn("defaultRole", rows["c:intake"]["meta"])
        self.assertNotIn("c:auto", rows)
