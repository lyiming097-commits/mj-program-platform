"""Acceptance boundaries through document-backed tasks and the public task API."""
import json
import uuid
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from . import task_document as graph, task_views as api
from .models import (
    TaskCompanyTreePermission, TaskDepartment, TaskDepartmentTreePermission, TaskFollow, TaskItem,
    TaskMindMapDocument, TaskTreeNode,
)
from .task_document_service import execute
from .task_document_views import projection
from .test_task_document_safety import DocumentFixture, actor


class TaskAcceptanceDocumentEdgeTests(DocumentFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.directory[1].extend({"userId": user, "name": user, "status": "active", "accountStatus": "enabled"}
            for user in ("replacement", "viewer"))

    def create(self, **fields):
        result = execute(actor(), self.command(action="create", type="task",
            task={"content": "文档中的任务", **fields}))
        return TaskItem.objects.get(pk=result["taskId"]), result["nodeIds"][0]

    def process(self, task, user, action, *, admin=False, **fields):
        task.refresh_from_db()
        self.workspace.refresh_from_db()
        request = actor(user, path=f"/api/task-management/tasks/{task.pk}/process", data={
            "action": action, "version": task.version, "revision": self.workspace.revision, "orgRevision": 1,
            "expectedWorkflowStage": task.workflow_stage, **fields})
        request.auth_can_use_system_admin = request._task_company_admin = admin
        response = api.task_process_records(request, task.pk)
        task.refresh_from_db()
        return response

    def accept(self, task, user="other"):
        task.refresh_from_db()
        due = timezone.localdate() + timedelta(days=20)
        response = self.process(task, user, "accepted", operationId=str(uuid.uuid4()),
            expectedCompletionDate=due.isoformat(), contentHtml=("<p>等待前置工作，申请延期</p>"
                if task.estimated_completion_date and due > task.estimated_completion_date else ""))
        self.assertEqual(response.status_code, 201, response.content)
        task.refresh_from_db()
        return response

    def edit(self, task, *, admin=False, **fields):
        task.refresh_from_db()
        self.workspace.refresh_from_db()
        request = actor("viewer" if admin else "me", method="patch", path=f"/api/task-management/tasks/{task.pk}", data={
            "version": task.version, "revision": self.workspace.revision, "orgRevision": 1, **fields})
        request.auth_can_use_system_admin = request._task_company_admin = admin
        if admin:
            request.META["HTTP_X_TASK_ADMINISTRATOR_MODE"] = "1"
        response = api.task_item(request, task.pk)
        self.assertEqual(response.status_code, 200, response.content)
        task.refresh_from_db()
        return json.loads(response.content)["item"]

    def test_document_creation_initializes_acceptance_independently_of_dates(self):
        today = timezone.localdate()
        for assignees, expected in [(["me"], "accepted"), (["other"], "pending_acceptance"), ([], "unassigned")]:
            for start, schedule in [("", "not_started"), ((today + timedelta(days=1)).isoformat(), "not_started"),
                    (today.isoformat(), "processing")]:
                with self.subTest(assignees=assignees, start=start):
                    task, node = self.create(assigneeUserIds=assignees, startDate=start)
                    item = api._serialize_task(task, actor(), self.workspace)
                    self.assertEqual(item["acceptanceState"], expected)
                    self.assertEqual(item["scheduleState"], schedule)
                    self.assertEqual(item["workflowState"], schedule if expected == "accepted" else expected)
                    self.assertEqual(task.original_document_id, self.map.pk)
                    self.assertEqual(task.original_document_node_id, node)
                    self.assertEqual(task.accepted_by_user_id, "me" if expected == "accepted" else "")
        self.assertFalse(TaskTreeNode.objects.exists(), "document creation cannot recreate legacy position rows")

    def test_new_unassigned_task_cannot_be_accepted_or_completed_by_creator(self):
        task, _ = self.create(assigneeUserIds=[], startDate="")
        for action in ("accepted", "completed"):
            with self.subTest(action=action):
                before = task.version
                response = self.process(task, "me", action, expectedCompletionDate="2099-12-31")
                self.assertIn(response.status_code, (403, 409), response.content)
                self.assertEqual(task.version, before)
                self.assertEqual(api._task_workflow_state(task), "unassigned")
        progress = self.process(task, "me", "progress", contentHtml="<p>先登记情况，不代表接受任务</p>")
        self.assertEqual(progress.status_code, 201, progress.content)
        self.assertEqual(api._task_workflow_state(task), "unassigned")
        self.assertIsNone(task.accepted_at)

    def test_reassignment_resets_acceptance_but_noop_and_content_edits_do_not(self):
        task, _ = self.create(assigneeUserIds=["other"], startDate="")
        accepted = self.accept(task)
        self.assertEqual(json.loads(accepted.content)["item"]["workflowState"], "not_started")
        first_acceptance = (task.accepted_at, task.accepted_by_user_id)
        due = task.estimated_completion_date
        self.edit(task, content="仅改标题", assigneeUserIds=["other"])
        self.assertEqual(task.acceptance_state, "accepted")
        self.assertEqual((task.accepted_at, task.accepted_by_user_id), first_acceptance)
        self.edit(task, assigneeUserIds=["replacement"])
        self.assertEqual(task.acceptance_state, "pending_acceptance")
        self.assertIsNone(task.accepted_at)
        self.assertEqual(task.accepted_by_user_id, "")
        self.assertEqual(task.estimated_completion_date, due)
        self.assertIsNone(task.start_date)
        self.assertEqual(list(task.assignees.values_list("user_id", flat=True)), ["replacement"])
        denied = self.process(task, "other", "accepted", expectedCompletionDate="2099-12-31")
        self.assertEqual(denied.status_code, 409, denied.content)
        self.accept(task, "replacement")
        self.edit(task, assigneeUserIds=[])
        self.assertEqual(api._task_workflow_state(task), "unassigned")
        self.assertIsNone(task.accepted_at)
        self.edit(task, assigneeUserIds=["me"])
        self.assertEqual(task.acceptance_state, "accepted")
        self.assertEqual(task.accepted_by_user_id, "me")

    def test_reassignment_invalidates_previous_assignees_pending_completion(self):
        task, _ = self.create(assigneeUserIds=["other"], completionConfirmationRequired=True)
        self.accept(task)
        submitted = self.process(task, "other", "completed")
        self.assertEqual(submitted.status_code, 201, submitted.content)
        self.assertEqual(task.workflow_stage, "pending_confirmation")
        self.edit(task, admin=True, assigneeUserIds=["replacement"])
        self.assertEqual(task.workflow_stage, "processing")
        self.assertEqual(task.acceptance_state, "pending_acceptance")
        self.assertEqual(task.pending_action, "")
        self.assertIsNone(task.pending_abandon_record_id)
        stale_approval = self.process(task, "me", "archived")
        self.assertEqual(stale_approval.status_code, 409, stale_approval.content)

    def test_reassignment_to_sender_auto_accepts_for_every_start_date(self):
        today = timezone.localdate()
        for start, expected in [("", "not_started"), ((today + timedelta(days=2)).isoformat(), "not_started"),
                (today.isoformat(), "processing"), ((today - timedelta(days=2)).isoformat(), "processing")]:
            with self.subTest(start=start):
                task, _ = self.create(assigneeUserIds=["other"], startDate=start,
                    estimatedCompletionDate=(today + timedelta(days=30)).isoformat())
                dates = (task.start_date, task.estimated_completion_date)
                result = self.edit(task, assigneeUserIds=["me"])
                self.assertEqual(result["acceptanceState"], "accepted")
                self.assertEqual(result["workflowState"], expected)
                self.assertEqual(result["acceptedByUserId"], "me")
                self.assertEqual((task.start_date, task.estimated_completion_date), dates)
                accepted_at = task.accepted_at
                self.edit(task, assigneeUserIds=["me"], content="接收不应重置")
                self.assertEqual(task.accepted_at, accepted_at)
                result = self.edit(task, assigneeUserIds=["replacement"])
                self.assertEqual(result["workflowState"], "pending_acceptance")
                self.assertIsNone(task.accepted_at)

    def test_reselecting_sender_repairs_old_pending_state_without_moving_nodes(self):
        task, _ = self.create(assigneeUserIds=["me"], startDate="")
        TaskItem.objects.filter(pk=task.pk).update(acceptance_state="pending_acceptance", accepted_at=None,
            accepted_by_user_id="", accepted_by_name="")
        before = list(TaskMindMapDocument.objects.order_by("pk").values("pk", "document", "revision"))
        result = self.edit(task, assigneeUserIds=["me"])
        self.assertEqual(result["workflowState"], "not_started")
        self.assertEqual(task.accepted_by_user_id, "me")
        self.assertEqual(list(TaskMindMapDocument.objects.order_by("pk").values("pk", "document", "revision")), before)

    def test_independent_subtree_copy_does_not_copy_execution_or_assignment_metadata(self):
        for stage, pending in [("completed", ""), ("pending_confirmation", "complete"),
                ("pending_confirmation", "terminate")]:
            with self.subTest(stage=stage, pending=pending):
                task, node = self.create(assigneeUserIds=["other"], participantUserIds=["replacement"],
                    startDate="2026-11-01", estimatedCompletionDate="2026-11-30",
                    detailHtml="<p>要保留的正文</p>", taskLabels=["重要"], planningHorizon="long",
                    completionConfirmationRequired=True)
                self.accept(task)
                TaskItem.objects.filter(pk=task.pk).update(workflow_stage=stage, pending_action=pending,
                    ended_at=timezone.now() if stage == "completed" else None,
                    timeline_history=[{"startDate": "2026-01-01"}])
                TaskFollow.objects.create(task=task, user_id="other")
                text = execute(actor(), self.command(action="create", type="text", text="保留文本子级", targetId=node))
                child, _ = self.create(assigneeUserIds=["me"], startDate="")
                execute(actor(), self.command(action="move", nodeIds=[child.original_document_node_id],
                    targetId=text["nodeIds"][0]))
                task.refresh_from_db()
                old_ids = set(TaskItem.objects.values_list("pk", flat=True))
                result = execute(actor(), self.command(action="copy", nodeIds=[node], taskVersions={
                    str(task.pk): task.version, str(child.pk): child.version}))
                copies = list(TaskItem.objects.exclude(pk__in=old_ids))
                self.assertEqual(len(copies), 2)
                self.assertEqual(len(result["nodeIds"]), 3)
                copied_parent = next(row for row in copies if row.detail_html)
                self.assertEqual(copied_parent.content, task.content)
                self.assertEqual(copied_parent.detail_html, task.detail_html)
                for copy in copies:
                    self.assertEqual(api._task_workflow_state(copy), "unassigned")
                    self.assertEqual(copy.workflow_stage, "processing")
                    self.assertEqual(copy.pending_action, "")
                    for field in ("start_date", "estimated_completion_date", "ended_at", "accepted_at", "pending_abandon_record_id"):
                        self.assertIsNone(getattr(copy, field), field)
                    self.assertEqual(copy.accepted_by_user_id, "")
                    self.assertEqual(copy.assignee_user_id, "")
                    self.assertIsNone(copy.assignee_department_id)
                    self.assertFalse(copy.assignees.exists())
                    self.assertFalse(copy.participants.exists())
                    self.assertFalse(copy.follows.exists())
                    self.assertEqual(copy.task_labels, [])
                    self.assertEqual(copy.planning_horizon, "short")
                    self.assertFalse(copy.completion_confirmation_required)
                    self.assertEqual(copy.timeline_history, [])
                    self.assertFalse(copy.process_records.exclude(action="created").exists())
                task.refresh_from_db()
                self.assertEqual(task.workflow_stage, stage)
                self.assertEqual(task.pending_action, pending)
                self.assertEqual(task.assignee_user_id, "other")

    def test_cross_document_reference_shares_acceptance_without_resetting_source(self):
        task, node = self.create(assigneeUserIds=["other"], startDate="")
        other = TaskMindMapDocument.objects.create(key="memo:other", kind="memo", scope="person",
            owner_user_id="other", document=graph.new_document("接收人的备忘录"))
        result = execute(actor("other"), {**self.command(action="create", type="reference", taskId=str(task.pk)),
            "mapId": str(other.pk), "mapVersions": {str(other.pk): other.revision}})
        self.assertEqual(TaskItem.objects.count(), 1)
        self.accept(task)
        self.map.refresh_from_db()
        other.refresh_from_db()
        for document, user in ((self.map, "me"), (other, "other")):
            data = projection(actor(user), document, self.workspace)
            visible = next(row for row in data["tasks"] if row["id"] == str(task.pk))
            self.assertEqual(visible["acceptanceState"], "accepted")
            self.assertEqual(visible["scheduleState"], "not_started")
            self.assertEqual(visible["acceptedByUserId"], "other")
        self.assertEqual(graph.index(other.document)[result["nodeIds"][0]]["type"], "reference")
        self.assertEqual(task.original_document_node_id, node)

    def test_only_initiator_can_confirm_personal_task_even_for_source_admin(self):
        task, _ = self.create(assigneeUserIds=["other"], completionConfirmationRequired=True)
        self.accept(task)
        submitted = self.process(task, "other", "completed")
        self.assertEqual(submitted.status_code, 201, submitted.content)
        rejected = self.process(task, "viewer", "archived", admin=True)
        self.assertEqual(rejected.status_code, 403, rejected.content)
        self.assertEqual(task.workflow_stage, "pending_confirmation")
        approved = self.process(task, "me", "archived")
        self.assertEqual(approved.status_code, 201, approved.content)
        self.assertEqual(task.workflow_stage, "completed")

    def test_department_acceptance_requires_department_management_permission(self):
        department = TaskDepartment.objects.create(name="接收部门", auth_department_id=100,
            directory_source="dingtalk", is_selectable=True)
        self.directory[0].append({"deptId": 100, "name": department.name})
        for user, level in (("other", "manage"), ("viewer", "view")):
            TaskDepartmentTreePermission.objects.create(department=department, scope_type="employee",
                target_id=user, permission_level=level)
        TaskCompanyTreePermission.objects.create(scope_type="employee", target_id="me", permission_level="manage")
        company = TaskMindMapDocument.objects.create(key="company", scope="company", document=graph.new_document("公司"))
        creator = actor()
        creator.auth_can_use_system_admin = creator._task_company_admin = True
        created = execute(creator, {**self.command(action="create", type="task",
            task={"content": "公司交办部门", "assigneeDepartmentId": str(department.pk), "startDate": ""}),
            "mapId": str(company.pk), "mapVersions": {str(company.pk): company.revision}})
        task = TaskItem.objects.get(pk=created["taskId"])
        denied = self.process(task, "viewer", "accepted", expectedCompletionDate="2099-12-31")
        self.assertEqual(denied.status_code, 409, denied.content)
        premature = self.process(task, "other", "completed")
        self.assertEqual(premature.status_code, 409, premature.content)
        self.accept(task, "other")
        self.assertEqual(task.accepted_by_user_id, "other")
        self.assertEqual(task.assignee_department_id, department.pk)
        self.assertEqual(task.assignee_user_id, "")
        self.assertFalse(task.assignees.exists())
        for user in ("viewer", "me"):
            with self.subTest(non_responsible=user):
                denied = self.process(task, user, "completed")
                self.assertEqual(denied.status_code, 403, denied.content)
                self.assertEqual(task.workflow_stage, "processing")
        completed = self.process(task, "other", "completed")
        self.assertEqual(completed.status_code, 201, completed.content)
        self.assertEqual(task.workflow_stage, "completed")
