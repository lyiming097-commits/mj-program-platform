"""Malformed JSON shapes across every compatibility command, on isolated storage."""
from copy import deepcopy
import uuid

from django.db import transaction
from django.test import TestCase

from . import task_document as graph
from .models import TaskItem, TaskMindMapOperation
from .task_document_service import execute
from .task_permissions import TaskDomainError
from .test_task_document_safety import DocumentFixture, actor


class TaskDocumentCommandBoundaryTests(DocumentFixture, TestCase):
    def test_all_aliases_reject_or_safely_handle_nested_json_shapes(self):
        task, node = self.task()
        position = f"map:{self.map.pk}:{node}"
        root = f"map:{self.map.pk}:root"
        aliases = {
            "createTask": [{"content": "任务", "targetNodeId": root}],
            "createCategory": [{"name": "标签", "targetNodeId": root}],
            "createTodoCategory": ["标签", {"parentId": root}],
            "updateTask": [position, {"content": "标题"}],
            "updateCategory": [position, {"name": "标题"}],
            "updateTodoCategory": [position, {"name": "标题"}],
            "moveTaskNode": [position, {"targetNodeId": root}],
            "moveTask": [position, {"targetNodeId": root}],
            "batchTransferTreeNodes": [{"sources": [position], "targetNodeId": root}],
            "referenceAcrossViews": [{"sources": [position], "targetNodeId": root}],
            "moveTodoTimelineNodes": [{"sources": [position], "target": {"id": root}}],
            "actOnTodoTimelineNodes": [{"sources": [position], "target": {"id": root}}],
            "createTaskNode": [{"taskId": str(task.pk), "targetNodeId": root}],
            "createTaskReference": [{"taskId": str(task.pk), "targetNodeId": root}],
            "groupSelectedNodes": [[position], "父标签", {}, "label"],
            "convertSelectedNodes": [[position], "label", {}],
            "removeTaskNodes": [[position]],
            "deleteSelectedNodes": [[position]],
            "removeTaskNode": [position],
            "deleteTaskNode": [position],
            "deleteTodoCategory": [position],
            "deleteCategory": [position],
            "setNodePresentation": [position, "label", {}],
            "deleteTask": [str(task.pk), {"sourceNodeId": position}],
            "changeTaskPool": [{"action": "arrange", "taskId": str(task.pk)}],
        }
        malformed = (None, True, [], ["value"], {}, {"value": 1})
        fields = ("action", "mode", "displayType", "kind", "sources", "target", "targetTimeline",
            "sourceTimeline", "sourceRevision", "taskVersions", "placement", "includeDescendants",
            "treeScope", "treeDepartmentId", "treeViewId", "todoTimelineRevision", "sourceDepartmentInbox")
        counts = {"accepted": 0, "client_errors": 0}
        before = deepcopy(self.map.document)
        operation_count = TaskMindMapOperation.objects.count()
        for method, base in aliases.items():
            mutations = []
            for index, value in enumerate(base):
                for malformed_value in malformed:
                    args = deepcopy(base)
                    args[index] = malformed_value
                    mutations.append((f"args[{index}]", malformed_value, args))
                if isinstance(value, dict):
                    for field in fields:
                        for malformed_value in malformed:
                            args = deepcopy(base)
                            args[index][field] = malformed_value
                            mutations.append((f"args[{index}].{field}", malformed_value, args))
            for path, value, args in mutations:
                with self.subTest(method=method, path=path, value=value), transaction.atomic():
                    try:
                        execute(actor(), {"operationId": str(uuid.uuid4()), "orgRevision": 1,
                            "method": method, "args": args, "context": {
                                "mapVersions": {str(self.map.pk): self.map.revision},
                                "taskVersions": {str(task.pk): task.version}}})
                        counts["accepted"] += 1
                    except (TaskDomainError, graph.DocumentError):
                        counts["client_errors"] += 1
                    finally:
                        transaction.set_rollback(True)
        self.map.refresh_from_db()
        self.assertEqual(self.map.document, before)
        self.assertEqual(TaskItem.objects.count(), 1)
        self.assertEqual(TaskMindMapOperation.objects.count(), operation_count)
        print(f"Document command JSON boundary: {len(aliases)} aliases; {counts}")
