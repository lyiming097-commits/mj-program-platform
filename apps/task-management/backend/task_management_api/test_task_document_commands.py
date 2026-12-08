"""Execute UI command aliases against real document/task storage."""
import uuid
from unittest.mock import patch

from django.test import TestCase

from . import task_document as graph
from .models import TaskItem, TaskMindMapDocument, TaskMindMapOperation
from .task_document_service import execute
from .task_permissions import TaskDomainError
from .test_task_document_safety import DocumentFixture, actor


class TaskDocumentCommandContractTests(DocumentFixture, TestCase):
    def call(self, method, *args):
        return execute(actor(), {"operationId": str(uuid.uuid4()), "orgRevision": 1,
            "method": method, "args": list(args), "context": {
                "mapVersions": {str(doc.pk): doc.revision for doc in TaskMindMapDocument.objects.all()},
                "taskVersions": {str(task.pk): task.version for task in TaskItem.objects.all()},
            }})

    def position(self, node):
        return f"map:{self.map.pk}:{node}"

    def rows(self):
        self.map.refresh_from_db()
        return graph.index(self.map.document)

    def test_category_and_timeline_create_rename_delete_aliases_keep_text_only(self):
        cases = [
            ("createTask", "updateTask", "deleteCategory", {"content": "起始", "displayType": "label"}),
            ("createCategory", "updateCategory", "deleteSelectedNodes", {"name": "起始"}),
            ("createTodoCategory", "updateTodoCategory", "deleteTodoCategory", {}),
        ]
        for create, update, delete, fields in cases:
            with self.subTest(create=create):
                fields["parentId"] = self.position("root")
                saved = self.call(create, "起始", fields) if create == "createTodoCategory" else self.call(create, fields)
                node = saved["nodeIds"][0]
                self.assertEqual(self.rows()[node]["text"], "起始")
                self.call(update, self.position(node), {"name": "改名", "content": "改名"})
                self.assertEqual(self.rows()[node]["text"], "改名")
                self.call(delete, [self.position(node)] if delete == "deleteSelectedNodes" else self.position(node))
                self.assertNotIn(node, self.rows())
        self.assertFalse(TaskItem.objects.exists())

    def test_group_convert_and_direct_reference_preserve_one_body(self):
        text = self.call("createCategory", {"name": "下级", "parentId": self.position("root")})["nodeIds"][0]
        parent = self.call("groupSelectedNodes", [self.position(text)], "文本父级", {})["nodeIds"][0]
        self.assertEqual(self.rows()[text]["parentId"], parent)
        self.call("convertSelectedNodes", [self.position(parent)], "task", {})
        task = TaskItem.objects.get(is_deleted=False)
        self.assertEqual(task.original_document_node_id, parent)
        reference = self.call("createTaskReference", {"taskId": str(task.pk), "targetNodeId": self.position("root")})["nodeIds"][0]
        self.assertEqual(self.rows()[reference]["type"], "reference")
        self.call("setNodePresentation", self.position(reference), "label", {})
        self.assertEqual(self.rows()[reference]["type"], "text")
        self.assertEqual(TaskItem.objects.filter(is_deleted=False).count(), 1)
        self.call("setNodePresentation", self.position(parent), "label", {})
        self.assertFalse(TaskItem.objects.filter(is_deleted=False).exists())
        task_parent = self.call("groupSelectedNodes", [self.position(parent)], "任务父级", {}, "task")["nodeIds"][0]
        self.assertEqual(self.rows()[parent]["parentId"], task_parent)
        self.assertEqual(self.rows()[task_parent]["type"], "task")
        self.assertEqual(TaskItem.objects.filter(is_deleted=False).count(), 1)

    def test_move_aliases_move_the_selected_branch_without_copying(self):
        for method in ("moveTaskNode", "moveTask", "batchTransferTreeNodes"):
            with self.subTest(method=method):
                branch = self.call("createCategory", {"name": "移动", "parentId": self.position("root")})["nodeIds"][0]
                child = self.call("createCategory", {"name": "保留下级", "parentId": self.position(branch)})["nodeIds"][0]
                target = self.call("createCategory", {"name": "目标", "parentId": self.position("root")})["nodeIds"][0]
                options = {"targetNodeId": self.position(target), "placement": "inside"}
                if method == "batchTransferTreeNodes":
                    self.call(method, {**options, "sources": [self.position(branch)]})
                else:
                    self.call(method, self.position(branch), options)
                rows = self.rows()
                self.assertEqual(rows[branch]["parentId"], target)
                self.assertEqual(rows[child]["parentId"], branch)
        self.assertFalse(TaskItem.objects.exists())

    def test_remove_aliases_never_delete_referenced_task(self):
        task, original = self.task()
        for method in ("removeTaskNodes", "removeTaskNode", "deleteTaskNode"):
            with self.subTest(method=method):
                reference = self.call("createTaskReference", {"taskId": str(task.pk), "targetNodeId": self.position("root")})["nodeIds"][0]
                value = [self.position(reference)] if method == "removeTaskNodes" else self.position(reference)
                self.call(method, value)
                self.assertNotIn(reference, self.rows())
                self.assertIn(original, self.rows())
                self.assertFalse(TaskItem.objects.get(pk=task.pk).is_deleted)

    def test_global_delete_uses_canonical_body_with_or_without_explicit_position(self):
        for explicit in (False, True):
            with self.subTest(explicit=explicit):
                task, original = self.task()
                reference = self.call("createTaskReference", {"taskId": str(task.pk), "targetNodeId": self.position("root")})["nodeIds"][0]
                options = {"version": task.version}
                if explicit:
                    options["sourceNodeId"] = self.position(original)
                self.call("deleteTask", str(task.pk), options)
                self.assertTrue(TaskItem.objects.get(pk=task.pk).is_deleted)
                self.assertNotIn(original, self.rows())
                self.assertEqual(self.rows()[reference]["type"], "text")
                self.assertEqual(self.rows()[reference]["text"], task.content)

    def test_alias_invalid_target_and_mixed_map_selection_are_atomic(self):
        text = self.call("createCategory", {"name": "保持", "parentId": self.position("root")})["nodeIds"][0]
        other = TaskMindMapDocument.objects.create(key="memo:me", kind="memo", scope="person", owner_user_id="me",
            document=graph.new_document("备忘录"))
        before = TaskMindMapOperation.objects.count()
        cases = [
            ("moveTask", [self.position(text), {"targetNodeId": "map:bad:root"}]),
            ("groupSelectedNodes", [[self.position(text), f"map:{other.pk}:root"], "不能合并", {}]),
            ("createTaskReference", [{"taskId": "bad", "targetNodeId": self.position("root")}]),
            ("updateCategory", [self.position(text), []]),
        ]
        for method, args in cases:
            with self.subTest(method=method), self.assertRaises((TaskDomainError, graph.DocumentError)):
                self.call(method, *args)
        self.assertEqual(TaskMindMapOperation.objects.count(), before)
        self.assertEqual(self.rows()[text]["text"], "保持")
        self.assertFalse(TaskItem.objects.exists())

    def test_global_delete_from_readonly_reference_needs_only_visible_map_version(self):
        from .task_document_undo import undo
        task, original = self.task()
        company = TaskMindMapDocument.objects.create(key="company", scope="company", task_ids=[str(task.pk)],
            document=graph.insert(graph.new_document("公司"), [
                {"id": "ref", "parentId": "", "type": "reference", "taskId": str(task.pk)},
            ], target_id="root"))
        result = execute(actor(), {"operationId": str(uuid.uuid4()), "orgRevision": 1,
            "method": "deleteTask", "args": [str(task.pk), {
                "sourceNodeId": f"map:{company.pk}:ref", "version": task.version}],
            "context": {"mapVersions": {str(company.pk): company.revision}}})
        self.assertEqual(result["deletedTaskIds"], [str(task.pk)])
        self.assertTrue(TaskItem.objects.get(pk=task.pk).is_deleted)
        self.assertNotIn(original, self.rows())
        company.refresh_from_db()
        self.assertEqual(graph.index(company.document)["ref"]["text"], task.content)
        undo(actor(), {"token": result["undo"]["token"], "orgRevision": 1})
        self.assertFalse(TaskItem.objects.get(pk=task.pk).is_deleted)
        self.assertIn(original, self.rows())
        company.refresh_from_db()
        self.assertIn("ref", graph.index(company.document))

    def test_global_delete_from_reference_still_rejects_noncreator(self):
        task, original = self.task()
        reference = self.call("createTaskReference", {"taskId": str(task.pk), "targetNodeId": self.position("root")})["nodeIds"][0]
        TaskItem.objects.filter(pk=task.pk).update(created_by_user_id="other")
        with self.assertRaises(TaskDomainError) as caught:
            self.call("deleteTask", str(task.pk), {"sourceNodeId": self.position(reference), "version": task.version})
        self.assertEqual(caught.exception.code, "TASK_DELETE_FORBIDDEN")
        self.assertIn(original, self.rows())
        self.assertIn(reference, self.rows())
        self.assertFalse(TaskItem.objects.get(pk=task.pk).is_deleted)

    def test_global_delete_undo_rechecks_readonly_source_permission(self):
        from .task_document_undo import undo
        task, original = self.task()
        other = TaskMindMapDocument.objects.create(key="memo:other", kind="memo", scope="person", owner_user_id="other",
            task_ids=[str(task.pk)], document=graph.insert(graph.new_document("他人备忘录"), [
                {"id": "ref", "parentId": "", "type": "reference", "taskId": str(task.pk)},
            ], target_id="root"))
        with patch("task_management_api.task_views._personal_work_people", return_value=[{"userId": "other"}]):
            result = execute(actor(), {"operationId": str(uuid.uuid4()), "orgRevision": 1,
                "method": "deleteTask", "args": [str(task.pk), {
                    "sourceNodeId": f"map:{other.pk}:ref", "version": task.version}],
                "context": {"mapVersions": {str(other.pk): other.revision}}})
        with patch("task_management_api.task_views._personal_work_people", return_value=[]):
            with self.assertRaises(TaskDomainError) as caught:
                undo(actor(), {"token": result["undo"]["token"], "orgRevision": 1})
        self.assertEqual(caught.exception.code, "MAP_FORBIDDEN")
        self.assertTrue(TaskItem.objects.get(pk=task.pk).is_deleted)
        self.assertNotIn(original, self.rows())
        other.refresh_from_db()
        self.assertEqual(graph.index(other.document)["ref"]["type"], "text")
        self.assertEqual(graph.index(other.document)["ref"]["text"], "")
