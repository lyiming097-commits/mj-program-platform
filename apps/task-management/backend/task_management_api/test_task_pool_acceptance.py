"""Pool references are structural operations; explicit acceptance is separate."""
from datetime import timedelta
import json
import uuid
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from . import task_document as graph, task_pool, task_views as api
from .models import (TaskDepartment, TaskDepartmentTreePermission, TaskDepartmentUsageScope, TaskHistoryLog, TaskItem,
    TaskMindMapDocument, TaskMindMapOperation, TaskPoolState, TaskProcessRecord, TaskUserView)
from .task_document_service import execute
from .task_document_views import operations
from .task_permissions import TaskDomainError
from .test_task_document_safety import DocumentFixture, actor


class TaskPoolAcceptanceTests(DocumentFixture, TestCase):
    def incoming(self, **changes):
        values = dict(content="待接收任务", created_by_user_id="other", created_by_name="发起人",
            origin_scope="person", origin_user_id="other", source_scope="person", source_user_id="other",
            assignee_user_id="me", estimated_completion_date=timezone.localdate() + timedelta(days=10))
        values.update(changes)
        task = TaskItem.objects.create(**values)
        source = TaskMindMapDocument.objects.create(key=f"source:{task.pk}", scope="person", kind="collection",
            owner_user_id="other", task_ids=[str(task.pk)], document=graph.insert(graph.new_document(), [
                {"id": "original", "parentId": "", "type": "task", "taskId": str(task.pk)}], target_id="root"))
        TaskItem.objects.filter(pk=task.pk).update(original_document=source, original_document_node_id="original")
        task.refresh_from_db()
        return task

    def reference_command(self, task, *, document=None, **extra):
        document = document or self.map
        document.refresh_from_db()
        spec = {"action": "reference", "taskId": str(task.pk), "taskVersion": task.version,
            "recipient": {"kind": "person", "id": "me"}, **extra}
        return {"operationId": str(uuid.uuid4()), "orgRevision": 1, "action": "pool-reference",
            "mapId": str(document.pk), "mapVersions": {str(document.pk): document.revision}, "pool": spec}

    def assert_unmodified(self, task, document=None):
        task.refresh_from_db()
        (document or self.map).refresh_from_db()
        self.assertEqual(task.acceptance_state, "pending_acceptance")
        self.assertEqual(task.version, 1)
        self.assertFalse(TaskProcessRecord.objects.filter(task=task).exists())
        self.assertFalse(TaskMindMapOperation.objects.exists())
        self.assertEqual(len((document or self.map).document["nodes"]), 1)

    def test_reference_keeps_pending_dates_version_and_pool_without_business_history(self):
        start = timezone.localdate() + timedelta(days=2)
        task = self.incoming(start_date=start)
        body = self.reference_command(task, contentHtml="<p>不应写入处理记录</p>", expectedCompletionDate="2099-12-31")
        response = operations(actor(data=body))
        self.assertEqual(response.status_code, 200, response.content)
        result = json.loads(response.content)
        task.refresh_from_db()
        self.map.refresh_from_db()
        self.assertEqual(task.start_date, start)
        self.assertEqual(task.acceptance_state, "pending_acceptance")
        self.assertEqual(task.accepted_by_user_id, "")
        self.assertEqual(task.version, 1)
        self.assertIsNone(task.promised_completion_date)
        self.assertIsNone(task.pending_deadline_extension_id)
        row = self.map.document["nodes"][-1]
        self.assertEqual((row["type"], row["taskId"]), ("reference", str(task.pk)))
        self.assertNotEqual(task.original_document_id, self.map.pk)
        self.assertFalse(task.process_records.exists())
        self.assertFalse(TaskHistoryLog.objects.filter(target_id=str(task.pk), action="accepted").exists())
        self.assertNotIn("acceptanceCommitted", result)
        self.assertTrue(result["pool"]["acceptanceSupported"])
        self.assertTrue(result["pool"]["independentAcceptanceSupported"])
        self.assertEqual([row["task"]["id"] for row in result["pool"]["items"]], [str(task.pk)])
        self.assertEqual(result["pool"]["items"][0]["placementAction"], "reference")
        self.assertEqual(result["item"]["acceptanceState"], "pending_acceptance")
        self.assertTrue(result["item"]["independentAcceptanceSupported"])
        self.assertEqual(result["item"]["workflowState"], "pending_acceptance")
        self.assertIn("accepted", result["item"].get("availableProcessActions", []))
        self.assertIn("undo", result)
        self.assertEqual(TaskMindMapOperation.objects.get().undo_state["permissionMaps"], [str(self.map.pk)])

    def test_replay_cannot_duplicate_reference_or_record_and_changed_payload_conflicts(self):
        task = self.incoming()
        body = self.reference_command(task)
        first = execute(actor(), body)
        repeated = execute(actor(), body)
        self.assertTrue(repeated["replayed"])
        self.assertEqual(repeated["nodeIds"], first["nodeIds"])
        self.map.refresh_from_db()
        self.assertEqual(len(self.map.document["nodes"]), 2)
        self.assertFalse(TaskProcessRecord.objects.filter(task=task).exists())
        with self.assertRaises(TaskDomainError) as error:
            execute(actor(), {**body, "pool": {**body["pool"], "contentHtml": "改变操作"}})
        self.assertEqual(error.exception.code, "MAP_OPERATION_REUSED")
        from .task_document_undo import undo
        undo(actor(), {"token": "map:" + body["operationId"], "orgRevision": 1})
        self.map.refresh_from_db()
        self.assertEqual(len(self.map.document["nodes"]), 1)
        task.refresh_from_db()
        self.assertEqual(task.acceptance_state, "pending_acceptance")
        for _ in range(2):
            execute(actor(), self.reference_command(task))
        self.map.refresh_from_db()
        self.assertEqual(len(self.map.document["nodes"]), 3)

    def test_reference_needs_no_date_and_ignores_old_acceptance_date_fields(self):
        task = self.incoming(start_date=timezone.localdate(), estimated_completion_date=None)
        for due in (None, "", "invalid", (timezone.localdate() - timedelta(days=1)).isoformat()):
            with self.subTest(due=due):
                execute(actor(), self.reference_command(task, estimatedCompletionDate=due))
            task.refresh_from_db()
            self.assertEqual(task.acceptance_state, "pending_acceptance")
            self.assertEqual(task.version, 1)
            self.assertIsNone(task.estimated_completion_date)
            self.assertIsNone(task.promised_completion_date)
        body = {"operationId": str(uuid.uuid4()), "orgRevision": 1, "method": "changeTaskPool",
            "context": {"mapVersions": {}}, "args": [{"action": "reference", "taskId": str(task.pk),
                "taskVersion": 1, "recipient": {"kind": "person", "id": "me"},
                "targetTimeline": {"effectiveDate": timezone.localdate().isoformat(), "dailyArrangement": True}}]}
        result = execute(actor(), body)
        self.assertNotIn("acceptanceCommitted", result)
        self.assertTrue(TaskMindMapDocument.objects.filter(kind="daily").exists())

    def test_write_failure_rolls_back_acceptance_history_and_reference(self):
        task = self.incoming()
        with patch("task_management_api.task_document_service._write", side_effect=graph.DocumentError("提交失败")):
            with self.assertRaises(graph.DocumentError):
                execute(actor(), self.reference_command(task))
        self.assert_unmodified(task)
        self.assertFalse(TaskHistoryLog.objects.exists())

    def test_stale_versions_receiver_and_malformed_payload_cannot_write(self):
        task = self.incoming()
        cases = [{"pool": {"taskVersion": 0}}, {"mapVersions": {str(self.map.pk): 99}},
            {"pool": {"recipient": {"kind": []}}}, {"pool": {"recipient": []}},
            {"pool": {"taskId": [str(task.pk)]}}, {"placement": []}, {"targetId": ["root"]}, {"targetId": []},
            {"mapVersions": []}, {"targetId": "deleted-node"}]
        for changes in cases:
            body = self.reference_command(task)
            if "pool" in changes:
                changes = {**changes, "pool": {**body["pool"], **changes["pool"]}}
            with self.subTest(changes=changes), self.assertRaises((TaskDomainError, graph.DocumentError)):
                execute(actor(), {**body, **changes})
            self.assert_unmodified(task)

    def test_references_can_use_writable_custom_or_past_maps_without_acceptance(self):
        task = self.incoming()
        view = TaskUserView.objects.create(owner_user_id="me", name="自建视图", root_name="自建")
        custom = TaskMindMapDocument.objects.create(key=f"view:{view.pk}", kind="tree", scope="person",
            owner_user_id="me", view=view, document=graph.new_document())
        past = TaskMindMapDocument.objects.create(key="past", kind="daily", scope="person", owner_user_id="me",
            effective_date=timezone.localdate() - timedelta(days=1), document=graph.new_document())
        for document in (custom, past):
            with self.subTest(kind=document.kind):
                execute(actor(), self.reference_command(task, document=document))
            task.refresh_from_db()
            document.refresh_from_db()
            self.assertEqual(task.acceptance_state, "pending_acceptance")
            self.assertEqual(len(document.document["nodes"]), 2)
        with self.assertRaises(TaskDomainError):
            execute(actor("other"), self.reference_command(task))
        self.map.refresh_from_db()
        self.assertEqual(len(self.map.document["nodes"]), 1)

    def test_department_pool_reference_requires_target_manage_but_not_recipient_match(self):
        TaskDepartmentUsageScope.objects.create(key="custom-departments", rules=[])
        department = TaskDepartment.objects.create(name="接收部门", directory_source="custom", is_selectable=True)
        TaskDepartmentTreePermission.objects.create(department=department, scope_type="employee",
            target_id="me", permission_level="manage")
        TaskDepartmentTreePermission.objects.create(department=department, scope_type="employee",
            target_id="other", permission_level="view")
        document = TaskMindMapDocument.objects.create(key=f"department:{department.pk}", kind="tree",
            scope="department", department=department, document=graph.new_document())
        task = self.incoming(assignee_user_id="", assignee_department=department)
        recipient = {"kind": "department", "id": str(department.pk)}
        with self.assertRaises(TaskDomainError):
            execute(actor("other"), self.reference_command(task, document=document, recipient=recipient))
        execute(actor(), self.reference_command(task, recipient=recipient))
        result = execute(actor(), self.reference_command(task, document=document, recipient=recipient))
        self.assertTrue(result["departmentPoolChanged"])
        self.assertFalse(result["poolChanged"])
        task.refresh_from_db()
        self.assertEqual(task.accepted_by_user_id, "")
        self.assertEqual(task.acceptance_state, "pending_acceptance")
        self.assertEqual(task.assignee_department_id, department.pk)

    def test_nonrecipient_can_reference_readable_task_but_not_private_task(self):
        task = self.incoming(created_by_user_id="me", origin_user_id="me", source_user_id="me", assignee_user_id="other")
        result = execute(actor(), self.reference_command(task, recipient={"kind": "person", "id": "other"}))
        task.refresh_from_db()
        self.assertEqual(task.acceptance_state, "pending_acceptance")
        self.assertEqual(task.assignee_user_id, "other")
        self.assertIsNone(task.accepted_at)
        self.assertTrue(result["nodeIds"])
        private = self.incoming(assignee_user_id="other")
        with self.assertRaises(TaskDomainError) as error:
            execute(actor(), self.reference_command(private, recipient={"kind": "person", "id": "other"}))
        self.assertEqual(error.exception.code, "TASK_NOT_FOUND")
        self.map.refresh_from_db()
        self.assertEqual(len(self.map.document["nodes"]), 2)

    def test_pending_pool_ignores_existing_positions_creator_and_source(self):
        task = self.incoming()
        own = self.incoming(created_by_user_id="me")
        TaskItem.objects.filter(pk=own.pk).update(acceptance_state="pending_acceptance")
        accepted = self.incoming()
        TaskItem.objects.filter(pk=accepted.pk).update(acceptance_state="accepted")
        for stage in ("pending_confirmation", "completed", "terminated"):
            self.incoming(workflow_stage=stage, pending_action="complete" if stage == "pending_confirmation" else "")
        self.incoming(assignee_user_id="")
        for kind in ("collection", "memo"):
            document = self.map if kind == "collection" else TaskMindMapDocument.objects.create(
                key="memo:me", kind="memo", scope="person", owner_user_id="me", document=graph.new_document())
            document.document = graph.insert(document.document, [{"id": "existing", "parentId": "",
                "type": "reference", "taskId": str(task.pk)}], target_id="root")
            document.task_ids = [str(task.pk)]
            document.save()
        result = task_pool.payload_for(api, actor(), self.workspace, TaskPoolState(owner_user_id="me"))
        self.assertEqual({row["task"]["id"] for row in result["items"]}, {str(task.pk), str(own.pk)})
        self.assertEqual(next(row for row in result["items"] if row["task"]["id"] == str(task.pk))["scheduledCount"], 0)
        from .department_work import inbox_eligible
        self.assertFalse(inbox_eligible(task, None))

    def test_pool_read_does_not_scan_plan_membership_or_roll_dates_forward(self):
        task = self.incoming()
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        request = actor()
        request.method = "GET"
        with patch("task_management_api.task_pool.scheduled_counts", side_effect=AssertionError("计划计数不应参与待接收池")), \
                patch("task_management_api.task_document_pool.counts", side_effect=AssertionError("不扫描存留分支")), \
                patch("task_management_api.daily_arrangements.ensure_current", side_effect=AssertionError("读池不移动日期")), \
                CaptureQueriesContext(connection) as queries:
            response = task_pool.task_pool(request)
        self.assertEqual(response.status_code, 200, response.content)
        result = json.loads(response.content)["pool"]
        self.assertEqual([row["task"]["id"] for row in result["items"]], [str(task.pk)])
        self.assertTrue(all(row["sql"].lstrip().upper().startswith("SELECT") for row in queries))

    def test_memo_adapter_references_but_all_old_pool_acceptance_commands_fail(self):
        task = self.incoming()
        response = api.task_process_records(actor(data={"action": "accepted", "version": 1,
            "expectedWorkflowStage": "processing", "expectedCompletionDate": "2099-01-01"}), task.pk)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(json.loads(response.content)["code"], "POOL_ACCEPTANCE_COMMAND_REQUIRED")
        for action in ("arrange", "return", "accept"):
            body = {"operationId": str(uuid.uuid4()), "orgRevision": 1, "method": "changeTaskPool",
                "context": {"mapVersions": {}}, "args": [{"action": action, "sources": [{"kind": "task", "id": str(task.pk)}]}]}
            with self.assertRaises(TaskDomainError) as error:
                execute(actor(), body)
            self.assertEqual(error.exception.code, "POOL_ACCEPTANCE_COMMAND_REQUIRED")
        self.assert_unmodified(task)
        with self.assertRaises(TaskDomainError) as error:
            execute(actor(), {**self.reference_command(task), "action": "pool-accept"})
        self.assertEqual(error.exception.code, "POOL_ACCEPTANCE_COMMAND_REQUIRED")
        memo = TaskUserView.objects.create(owner_user_id="me", key="memo", name="备忘录", root_name="备忘录")
        body = {"operationId": str(uuid.uuid4()), "orgRevision": 1, "method": "changeTaskPool",
            "context": {"mapVersions": {}}, "args": [{"action": "reference", "taskId": str(task.pk),
                "taskVersion": 1, "recipient": {"kind": "person", "id": "me"}, "treeScope": "person",
                "treeViewId": str(memo.pk)}]}
        result = execute(actor(), body)
        self.assertEqual(TaskMindMapDocument.objects.get(pk=result["mapId"]).kind, "memo")
