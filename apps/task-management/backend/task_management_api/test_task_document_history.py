"""Document occurrence ACLs, structural audit transactions and historical state."""
import json
import uuid
from unittest.mock import patch

from django.db import connection
from django.test import RequestFactory, TestCase
from django.test.utils import CaptureQueriesContext

from . import task_document as graph, task_views as api
from .models import TaskAssignee, TaskHistoryLog, TaskItem, TaskMindMapDocument, TaskMindMapOperation, TaskProcessRecord
from .task_document_service import execute, _record_structure_history
from .test_task_document_safety import DocumentFixture, actor


class TaskDocumentHistoryTests(DocumentFixture, TestCase):
    def history(self, task, node=None, *, user="me", **params):
        request = RequestFactory().get("/history", {"includeProcess": "true",
            **({"nodeId": node} if node is not None else {}), **params})
        request.auth_user_id = request.auth_actor_user_id = user
        request.auth_user_name = user
        request.auth_can_use_system_admin = request._task_company_admin = False
        return api.history(request, "task", str(task.pk))

    def body(self, task, node=None, **params):
        response = self.history(task, node, **params)
        self.assertEqual(response.status_code, 200, response.content)
        return json.loads(response.content)

    def test_original_and_reference_history_validate_exact_document_position(self):
        task, original = self.task()
        other, other_node = self.task("另一个任务")
        reference = execute(actor(), self.command(action="create", type="reference", taskId=str(task.pk)))["nodeIds"][0]
        text = execute(actor(), self.command(action="create", type="text", text="文本"))["nodeIds"][0]
        for node in (original, reference):
            position = f"map:{self.map.pk}:{node}"
            result = self.body(task, position)
            self.assertEqual(result["nodeId"], position)
            self.assertTrue(any(item.get("nodeId") == position for item in result["items"]))
        for node in (other_node, text, "missing"):
            self.assertEqual(self.history(task, f"map:{self.map.pk}:{node}").status_code, 404)
        self.assertEqual(self.history(task, "map:not-a-uuid:node").status_code, 400)
        self.assertTrue(all(not item.get("nodeId") for item in self.body(task)["items"]))

    def test_long_document_node_ids_fit_persisted_history_and_round_trip(self):
        with patch.object(graph, "node_id", return_value="n" * 191):
            task, node = self.task("最长节点编号")
        position = f"map:{self.map.pk}:{node}"
        self.assertGreater(len(position), 64)
        self.assertTrue(TaskHistoryLog.objects.filter(node_id=position).exists())
        self.assertEqual(self.body(task, position)["nodeId"], position)

    def test_private_document_events_are_never_exposed_by_shared_task_access(self):
        task, original = self.task()
        private = TaskMindMapDocument.objects.create(key="collection:other", kind="collection", scope="person",
            owner_user_id="other", task_ids=[str(task.pk)], document=graph.insert(graph.new_document(),
                [{"id": "private", "type": "reference", "taskId": str(task.pk), "parentId": ""}], target_id="root"))
        TaskHistoryLog.objects.create(target_type="task", target_id=str(task.pk),
            node_id=f"map:{private.pk}:private", action="map_node_moved", summary="他人的私密布局")
        with patch.object(api, "_personal_work_people", return_value=[{"userId": "me"}]):
            self.assertEqual(self.history(task, f"map:{private.pk}:private").status_code, 404)
        self.assertNotIn("私密布局", str(self.body(task, f"map:{self.map.pk}:{original}")))
        first = self.body(task, f"map:{self.map.pk}:{original}")
        self.map.deleted_at = api.timezone.now()
        self.map.save(update_fields=["deleted_at"])
        self.assertEqual(self.history(task, f"map:{self.map.pk}:{original}", snapshot=first["snapshot"]).status_code, 404)

    def test_move_records_local_before_after_and_retry_is_idempotent(self):
        task, node = self.task()
        parent = execute(actor(), self.command(action="create", type="text", text="整理分组"))["nodeIds"][0]
        command = self.command(action="move", nodeIds=[node], targetId=parent)
        execute(actor(), command)
        audit = TaskHistoryLog.objects.get(action="map_node_moved", target_id=str(task.pk))
        self.assertEqual(audit.details["beforePosition"]["parentNodeId"], "root")
        self.assertEqual(audit.details["afterPosition"]["parentNodeId"], parent)
        self.assertEqual(audit.details["documentId"], str(self.map.pk))
        self.assertEqual(audit.actor_user_id, "me")
        count = TaskHistoryLog.objects.count()
        self.assertTrue(execute(actor(), command)["replayed"])
        self.assertEqual(TaskHistoryLog.objects.count(), count)
        feed = self.body(task, f"map:{self.map.pk}:{node}")
        self.assertEqual(feed["items"][0]["id"], str(audit.pk))
        self.assertNotIn("undo", feed["items"][0]["details"])

    def test_moving_text_parent_records_nested_task_but_sibling_reindex_is_not_an_action(self):
        task, node = self.task()
        other, other_node = self.task("兄弟任务")
        execute(actor(), self.command(action="move", nodeIds=[node], targetId=other_node, placement="after"))
        self.assertEqual(list(TaskHistoryLog.objects.filter(action="map_node_moved").values_list("target_id", flat=True)), [str(task.pk)])
        parent = execute(actor(), self.command(action="group", nodeIds=[node], type="text", text="父文本"))["nodeIds"][0]
        target = execute(actor(), self.command(action="create", type="text", text="目标文本"))["nodeIds"][0]
        execute(actor(), self.command(action="move", nodeIds=[parent], targetId=target))
        latest = TaskHistoryLog.objects.filter(action="map_node_moved", target_id=str(task.pk)).first()
        self.assertIn(target, latest.details["afterPosition"]["ancestorNodeIds"])

    def test_branch_history_batches_assignment_lookups_without_losing_legacy_assignment_state(self):
        tasks = TaskItem.objects.bulk_create([TaskItem(content=f"批量任务{index}", acceptance_state="accepted", start_date=None)
            for index in range(24)])
        TaskAssignee.objects.create(task=tasks[0], user_id="other", user_name="other")
        nodes = [{"id": f"task-{task.pk}", "type": "reference", "taskId": str(task.pk), "parentId": ""}
            for task in tasks]
        before = graph.insert(graph.new_document(), [
            {"id": "group", "parentId": "", "type": "text", "text": "分组"}, *nodes], target_id="root")
        self.map.document = graph.move(before, [row["id"] for row in nodes], target_id="group")
        self.map.task_ids = graph.task_ids(self.map.document)
        self.map.save(update_fields=["document", "task_ids"])
        with CaptureQueriesContext(connection) as queries:
            _record_structure_history(actor(), {"maps": {str(self.map.pk): {"before": before}}}, uuid.uuid4())
        assignment_queries = [row for row in queries if 'FROM "task_assignees"' in row["sql"]]
        self.assertEqual(len(assignment_queries), 1)
        events = {row.target_id: row for row in TaskHistoryLog.objects.filter(action="map_node_moved")}
        self.assertEqual(len(events), 24)
        self.assertEqual(events[str(tasks[0].pk)].details["workflowState"], "not_started")
        self.assertTrue(all(events[str(task.pk)].details["workflowState"] == "unassigned" for task in tasks[1:]))

    def test_failed_audit_rolls_back_document_and_operation_receipt(self):
        task, node = self.task()
        target = execute(actor(), self.command(action="create", type="text", text="分组"))["nodeIds"][0]
        command = self.command(action="move", nodeIds=[node], targetId=target)
        previous = self.map.document
        count = TaskHistoryLog.objects.count()
        with patch.object(api, "record_histories", side_effect=RuntimeError("audit unavailable")):
            with self.assertRaises(RuntimeError):
                execute(actor(), command)
        self.map.refresh_from_db()
        self.assertEqual(self.map.document, previous)
        self.assertEqual(TaskHistoryLog.objects.count(), count)
        self.assertFalse(TaskMindMapOperation.objects.filter(operation_id=command["operationId"]).exists())

    def test_undo_records_actual_restored_position_once_without_exposing_replay_state(self):
        from .task_document_undo import undo
        task, node = self.task()
        target = execute(actor(), self.command(action="create", type="text", text="分组"))["nodeIds"][0]
        result = execute(actor(), self.command(action="move", nodeIds=[node], targetId=target))
        payload = {"token": result["undo"]["token"], "orgRevision": 1}
        undo(actor(), payload)
        event = TaskHistoryLog.objects.get(action="map_node_moved_undone", target_id=str(task.pk))
        self.assertEqual(event.details["beforePosition"]["parentNodeId"], target)
        self.assertEqual(event.details["afterPosition"]["parentNodeId"], "root")
        self.assertTrue(event.details["isUndo"])
        count = TaskHistoryLog.objects.count()
        self.assertTrue(undo(actor(), payload)["replayed"])
        self.assertEqual(TaskHistoryLog.objects.count(), count)
        self.assertNotIn("undo", self.body(task, f"map:{self.map.pk}:{node}")["items"][0]["details"])

    def test_transfer_history_contains_only_current_document_locations(self):
        task, node = self.task()
        destination = TaskMindMapDocument.objects.create(key="memo:me", kind="memo", scope="person",
            owner_user_id="me", document=graph.new_document())
        result = execute(actor(), self.command(action="transfer", nodeIds=[node], destinationMapId=str(destination.pk),
            mapVersions={str(self.map.pk): self.map.revision, str(destination.pk): destination.revision}))
        current = f"map:{destination.pk}:{result['nodeIds'][0]}"
        body = self.body(task, current)
        self.assertNotIn(str(self.map.pk), str(body))
        self.assertEqual(self.history(task, f"map:{self.map.pk}:{node}").status_code, 404)
        self.assertTrue(TaskHistoryLog.objects.filter(node_id=f"map:{self.map.pk}:{node}", action="map_node_removed").exists())

    def test_creation_records_actual_state_and_does_not_change_when_task_later_changes(self):
        created = execute(actor(), self.command(action="create", type="task", task={"content": "没有开始日期",
            "startDate": None, "assigneeUserIds": ["me"]}))
        task = TaskItem.objects.get(pk=created["taskId"])
        record = TaskProcessRecord.objects.get(task=task, action="created")
        self.assertEqual(record.to_stage, "not_started")
        TaskItem.objects.filter(pk=task.pk).update(start_date=api.timezone.localdate(), workflow_stage="completed")
        body = self.body(task)
        self.assertEqual(body["items"][0]["processRecord"]["toState"], "not_started")
