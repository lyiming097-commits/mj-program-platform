"""Regressions found while reviewing the pending-inbox rollout."""
from datetime import timedelta
import json
import uuid
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.utils import timezone

from . import external_tasks, task_document as graph, task_pool, task_views as api
from . import test_task_pool_acceptance as acceptance_fixtures
from . import test_task_acceptance_references as reference_fixtures
from . import test_external_tasks as external_fixtures
from .models import (ExternalTaskAccess, ExternalTaskBinding, TaskDepartment, TaskDepartmentTreePermission,
    TaskDepartmentUsageScope, TaskItem, TaskMindMapDocument, TaskPoolState, TaskProcessRecord, TaskUserView)
from .task_document_service import execute
from .task_document_views import operations, projection
from .task_permissions import TaskDomainError, can_view_task
from .test_task_document_safety import DocumentFixture, actor


class PoolReviewTests(DocumentFixture, TestCase):
    incoming = acceptance_fixtures.TaskPoolAcceptanceTests.incoming
    reference_command = acceptance_fixtures.TaskPoolAcceptanceTests.reference_command
    assigned = reference_fixtures.TaskAcceptanceReferenceTests.assigned
    receiver = reference_fixtures.TaskAcceptanceReferenceTests.receiver
    command_for = reference_fixtures.TaskAcceptanceReferenceTests.command_for

    def test_person_source_retirement_preserves_authorized_department_title_and_children(self):
        TaskDepartmentUsageScope.objects.create(key="custom-departments", rules=[])
        department = TaskDepartment.objects.create(name="接收部门", directory_source="custom", is_selectable=True)
        TaskDepartmentTreePermission.objects.create(department=department, scope_type="employee",
            target_id="me", permission_level="manage")
        document = TaskMindMapDocument.objects.create(key=f"department:{department.pk}", kind="tree",
            scope="department", department=department, document=graph.new_document())
        task = self.incoming(assignee_user_id="", assignee_department=department)
        result = execute(actor(), self.reference_command(task, document=document,
            recipient={"kind": "department", "id": str(department.pk)}))
        task.refresh_from_db()
        self.assertTrue(can_view_task(actor(), task, self.workspace))
        child_result = execute(actor(), self.command_for(document, action="create", type="text",
            text="部门本地备注", targetId=result["nodeIds"][0]))
        source = task.original_document
        execute(actor("other"), self.command_for(source, action="delete",
            taskVersions={str(task.pk): task.version}, nodeIds=[task.original_document_node_id]))
        document.refresh_from_db()
        row = graph.index(document.document)[result["nodeIds"][0]]
        child = graph.index(document.document)[child_result["nodeIds"][0]]
        self.assertEqual((child["text"], child["parentId"]), ("部门本地备注", row["id"]))
        self.assertEqual((row["type"], row["text"]), ("text", task.content))

    def test_protection_capabilities_distinguish_single_removal_branch_delete_and_move(self):
        task, _ = self.assigned()
        document = self.receiver(task)
        value = projection(actor("other"), document, self.workspace, summaries=False)
        capabilities = value["nodeCapabilities"]
        self.assertFalse(capabilities["ref"]["canRemoveNode"])
        self.assertFalse(capabilities["ref"]["canConvertNode"])
        self.assertTrue(capabilities["ref"]["canMoveNode"])
        self.assertTrue(capabilities["ref"]["removalBlockedReason"])
        self.assertTrue(capabilities["group"]["canRemoveNode"])
        self.assertFalse(capabilities["group"]["canDeleteBranch"])
        self.assertTrue(capabilities["group"]["deleteBranchBlockedReason"])
        self.assertTrue(capabilities["child"]["canDeleteBranch"])
        self.receiver(task, kind="daily")
        value = projection(actor("other"), document, self.workspace, summaries=False)
        self.assertFalse(value["nodeCapabilities"]["ref"]["canRemoveNode"])
        self.assertFalse(value["nodeCapabilities"]["ref"]["canConvertNode"])
        self.assertFalse(value["nodeCapabilities"]["group"]["canDeleteBranch"])
        # Only another occurrence in the permanent collection releases this
        # protection; a date is an optional arrangement, not its replacement.
        document.document = graph.insert(document.document, [{"id": "another", "parentId": "",
            "type": "reference", "taskId": str(task.pk)}], target_id="root")
        document.save(update_fields=["document"])
        value = projection(actor("other"), document, self.workspace, summaries=False)
        self.assertTrue(value["nodeCapabilities"]["ref"]["canRemoveNode"])
        self.assertTrue(value["nodeCapabilities"]["ref"]["canConvertNode"])
        self.assertTrue(value["nodeCapabilities"]["group"]["canDeleteBranch"])
        self.assertEqual(value["nodeCapabilities"]["ref"]["removalBlockedReason"], "")

    def test_duplicate_references_in_one_branch_protect_branch_but_not_single_node(self):
        task, _ = self.assigned()
        document = self.receiver(task, duplicate=True)
        rows = graph.index(document.document)
        rows["ref2"]["parentId"] = "group"
        document.save(update_fields=["document"])
        value = projection(actor("other"), document, self.workspace, summaries=False)
        self.assertTrue(value["nodeCapabilities"]["ref"]["canRemoveNode"])
        self.assertTrue(value["nodeCapabilities"]["ref2"]["canDeleteBranch"])
        self.assertFalse(value["nodeCapabilities"]["group"]["canDeleteBranch"])
        view = TaskUserView.objects.create(owner_user_id="other", key="", name="另一个自建视图")
        self.receiver(task, kind="tree", view=view)
        self.receiver(task, kind="pool")
        value = projection(actor("other"), document, self.workspace, summaries=False)
        self.assertFalse(value["nodeCapabilities"]["group"]["canDeleteBranch"])

    def test_operations_response_supervision_uses_owner_projection_and_is_read_only(self):
        task = self.incoming(assignee_user_id="")
        body = self.command(action="create", type="text", text="触发回执")
        execute(actor(), body)
        document = self.map
        document.refresh_from_db()
        document.document = graph.insert(document.document, [{"id": "secret", "parentId": "",
            "type": "reference", "taskId": str(task.pk)}], target_id="root")
        document.task_ids = [str(task.pk)]
        document.save()
        viewer = actor("other", data=body)
        viewer.auth_can_use_system_admin = True
        viewer._task_company_admin = True
        with patch("task_management_api.task_document_views.service.execute", return_value={
                "ok": True, "mapVersions": {str(document.pk): document.revision}}), patch(
                "task_management_api.task_views._personal_work_people", return_value=[{"userId": "me"}, {"userId": "other"}]):
            response = operations(viewer)
        self.assertEqual(response.status_code, 200, response.content)
        value = json.loads(response.content)["taskMapDocuments"][0]
        self.assertEqual(value["tasks"], [])
        self.assertNotIn("secret", {row["id"] for row in value["document"]["nodes"]})
        self.assertFalse(value["canManage"])
        for flags in value["nodeCapabilities"].values():
            self.assertTrue(all(not flag for name, flag in flags.items() if name.startswith("can")))


@override_settings(TASK_EXTERNAL_PROVIDERS=external_fixtures.PROVIDERS)
class ExternalPoolReviewTests(DocumentFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.provider = patch("task_management_api.external_task_provider.call")
        self.source = self.provider.start()
        self.addCleanup(self.provider.stop)

    def seed(self, **changes):
        value = external_fixtures.source_item(creator={"userId": "other", "name": "other"},
            assignee={"userId": "me", "name": "me"}, **changes)
        self.source.return_value = {"items": [value], "nextCursor": "next", "hasMore": False}
        external_tasks.sync(actor(), "source-app")
        return ExternalTaskBinding.objects.select_related("task").get(external_id=value["id"]).task

    def pool(self):
        return task_pool.payload_for(api, actor(), self.workspace, TaskPoolState(owner_user_id="me"))

    def reference_command(self, task):
        self.map.refresh_from_db()
        return {"operationId": str(uuid.uuid4()), "orgRevision": 1, "method": "referenceAcrossViews",
            "context": {"mapVersions": {str(self.map.pk): self.map.revision}}, "args": [{
                "sources": [{"kind": "task", "id": str(task.pk), "taskVersion": task.version}],
                "targetNodeId": f"map:{self.map.pk}:root"}]}

    def test_external_without_local_node_arranges_as_reference_without_acceptance_write(self):
        task = self.seed()
        before = TaskItem.objects.values().get(pk=task.pk)
        self.assertIsNone(task.original_document_id)
        self.assertFalse(any(str(task.pk) in data for data in TaskMindMapDocument.objects.values_list("task_ids", flat=True)))
        item = self.pool()["items"][0]
        self.assertEqual(item["placementAction"], "reference")
        response = operations(actor(data=self.reference_command(task)))
        self.assertEqual(response.status_code, 200, response.content)
        self.map.refresh_from_db()
        self.assertEqual(self.map.document["nodes"][-1]["type"], "reference")
        self.assertEqual(TaskItem.objects.values().get(pk=task.pk), before)
        self.assertFalse(TaskProcessRecord.objects.filter(task=task).exists())
        self.assertEqual(self.pool()["items"], [])

    def test_revoked_external_task_is_not_visible_or_referenceable(self):
        task = self.seed()
        body = self.reference_command(task)
        ExternalTaskAccess.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.pool()["items"], [])
        with self.assertRaises(TaskDomainError) as error:
            execute(actor(), body)
        self.assertEqual(error.exception.code, "MAP_TASK_FORBIDDEN")
        self.map.refresh_from_db()
        self.assertEqual(len(self.map.document["nodes"]), 1)

    def test_finished_or_wrong_assignee_external_tasks_never_enter_pool(self):
        for status in ("completed", "terminated"):
            with self.subTest(status=status):
                self.seed(external_id=status, status=status, endedAt="2026-11-20T10:00:00+08:00")
        task = self.seed(external_id="someone-else")
        TaskItem.objects.filter(pk=task.pk).update(assignee_user_id="other")
        task.assignees.update(user_id="other")
        self.assertEqual(self.pool()["items"], [])
