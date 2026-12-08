"""Role, withdrawal and next-step authorization through real task endpoints."""
import json
from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless

from django.test import TestCase, TransactionTestCase
from django.db import connection, connections, close_old_connections
from django.utils import timezone

from . import task_views as api
from . import test_task_deadline_workflow as fixture
from .models import (TaskItem, TaskDepartment, TaskDepartmentMember, TaskMindMapDocument, TaskAssignee,
    TaskLeaderIntervention, TaskProcessRecord, TaskHistoryLog, TaskMindMapOperation)
from .task_permissions import can_accept_task, can_edit_task, can_manage_task_lifecycle
from .task_workflow_policy import can_transfer
from .test_task_document_safety import DocumentFixture, actor


class TaskWorkflowPolicyTests(DocumentFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.directory[1].append({"userId": "leader", "name": "主管", "status": "active", "accountStatus": "enabled"})
        self.today = timezone.localdate()
    incoming = fixture.TaskDeadlineWorkflowTests.incoming
    command = fixture.TaskDeadlineWorkflowTests.command
    process = fixture.TaskDeadlineWorkflowTests.process
    accept = fixture.TaskDeadlineWorkflowTests.accept

    def actions(self, task, user="me", admin=False):
        request = actor(user)
        request._task_company_admin = admin
        if admin:
            request.META["HTTP_X_TASK_ADMINISTRATOR_MODE"] = "1"
        return set(api._available_task_process_actions(task, request))

    def step(self, task, action, user="me", **values):
        status, body = self.process(task, action, user=user, **values)
        self.assertEqual(status, 201, body)
        task.refresh_from_db()
        return body

    def admin_request(self, task, *, action=None, patch=None):
        payload = self.command(task, action) if action else {
            "version": task.version, "revision": str(self.workspace.revision), "orgRevision": 1, **patch}
        req = actor("admin", method="post" if action else "patch", data=payload)
        req._task_company_admin = True
        req.META["HTTP_X_TASK_ADMINISTRATOR_MODE"] = "1"
        return api.task_process_records(req, task.pk) if action else api.task_item(req, task.pk)

    def test_role_matrix_active_pending_and_terminal(self):
        task = self.incoming(completion_confirmation_required=True)
        self.assertEqual(self.actions(task), {"accepted", "abort_requested", "extension_requested", "intervention_requested", "progress"})
        self.assertEqual(self.actions(task, "other"), {"completed_directly", "aborted_by_creator", "intervention_requested", "progress"})
        self.assertEqual(self.actions(task, "admin", True), {"completed_directly", "aborted_by_creator", "intervention_requested"})
        self.accept(task)
        self.step(task, "completed")
        self.assertEqual(self.actions(task), {"withdrawn", "progress"})
        self.assertEqual(self.actions(task, "other"), {"returned", "archived", "aborted_by_creator", "intervention_requested", "progress"})
        self.assertFalse(can_transfer(task, actor("me")))
        self.assertFalse(can_transfer(task, actor("other")))
        self.step(task, "archived", "other")
        self.assertEqual(self.actions(task), {"restarted", "task_archived", "progress"})
        self.assertEqual(self.actions(task, "other"), {"restarted", "task_archived", "progress"})
        self.assertEqual(self.actions(task, "admin", True), set())

    def test_unassigned_sender_can_terminate_without_administrator_mode(self):
        task = self.incoming(assignee_user_id="")
        self.assertEqual(self.actions(task, "other"), {"completed_directly", "aborted_by_creator", "progress"})
        self.assertTrue(can_transfer(task, actor("other")))
        self.assertEqual(self.actions(task, "me"), set())
        status, body = self.process(task, "aborted_by_creator", user="me", contentHtml="<p>不应有权限</p>")
        self.assertEqual(status, 404, body)
        self.assertEqual(body["code"], "TASK_NOT_FOUND")
        task.refresh_from_db()
        self.assertEqual(task.workflow_stage, "processing")
        self.step(task, "aborted_by_creator", "other", contentHtml="<p>发起人取消未分配任务</p>")
        self.assertEqual(task.workflow_stage, "terminated")
        self.assertIsNotNone(task.ended_at)
        self.assertEqual(self.actions(task, "other"), {"restarted", "task_archived", "progress"})

    def test_registration_submits_in_every_stage_without_changing_workflow(self):
        from .task_workflow_withdrawal import state
        cases = [
            ("unassigned", {"assignee_user_id": ""}),
            ("pending_acceptance", {}),
            ("not_started", {"acceptance_state": "accepted", "start_date": self.today + timedelta(days=2)}),
            ("processing", {"acceptance_state": "accepted"}),
            ("pending_confirmation", {"workflow_stage": "pending_confirmation", "pending_action": "complete"}),
            ("pending_confirmation", {"workflow_stage": "pending_confirmation", "pending_action": "terminate"}),
            ("completed", {"workflow_stage": "completed", "ended_at": timezone.now()}),
            ("terminated", {"workflow_stage": "terminated", "ended_at": timezone.now()}),
        ]
        for expected_state, changes in cases:
            task = self.incoming(**changes)
            if expected_state in {"not_started", "processing"}:
                self.accept(task)
            for user in (("other",) if expected_state == "unassigned" else ("me", "other")):
                with self.subTest(state=expected_state, pending=task.pending_action, user=user):
                    self.assertEqual(api._task_workflow_state(task), expected_state)
                    self.assertIn("progress", self.actions(task, user))
                    before, ended_at, version = state(task), task.ended_at, task.version
                    self.step(task, "progress", user, contentHtml="<p>各阶段补充处理记录</p>")
                    self.assertEqual(state(task), before)
                    self.assertEqual(task.ended_at, ended_at)
                    self.assertEqual(task.version, version + 1)
                    self.assertEqual(task.process_records.latest("id").action, "progress")

    def test_intervention_leader_can_register_without_consuming_decision_or_withdrawal(self):
        for decision in (None, "intervention_continued", "intervention_abandoned"):
            with self.subTest(decision=decision):
                task = self.incoming()
                self.step(task, "intervention_requested", interventionUserId="leader", contentHtml="<p>请协调</p>")
                if decision:
                    self.step(task, decision, "leader", expectedInterventionId=str(task.pending_leader_intervention_id),
                        contentHtml="<p>领导批复</p>")
                before_actions = self.actions(task, "leader")
                before_withdrawal, before_request = task.workflow_withdrawal, task.pending_leader_intervention_id
                self.assertIn("progress", before_actions)
                self.step(task, "progress", "leader", contentHtml="<p>补充协调情况</p>")
                self.assertEqual(self.actions(task, "leader"), before_actions)
                self.assertEqual(task.workflow_withdrawal, before_withdrawal)
                self.assertEqual(task.pending_leader_intervention_id, before_request)
                self.assertNotIn("progress", self.actions(task, "leader", True))
                self.assertNotIn("progress", self.actions(task, "viewer"))
                status, _body = self.process(task, "progress", user="viewer", contentHtml="<p>无业务权限</p>")
                self.assertEqual(status, 404)
                # Once the next handler acts, the leader's temporary access ends.
                if decision:
                    self.step(task, "completed_directly", "other")
                else:
                    self.step(task, "withdrawn", expectedSubmissionId=task.workflow_withdrawal["id"])
                self.assertNotIn("progress", self.actions(task, "leader"))
                status, _body = self.process(task, "progress", user="leader", contentHtml="<p>旧介入身份</p>")
                self.assertEqual(status, 404)

    def test_unassigned_admin_cannot_offer_intervention_even_when_also_sender(self):
        for stored_acceptance in ("pending_acceptance", "accepted"):
            with self.subTest(stored_acceptance=stored_acceptance):
                task = self.incoming(assignee_user_id="")
                TaskItem.objects.filter(pk=task.pk).update(acceptance_state=stored_acceptance)
                task.refresh_from_db()
                self.assertEqual(api._task_workflow_state(task), "unassigned")
                self.assertEqual(self.actions(task, "admin", True), {"completed_directly", "aborted_by_creator"})
                self.assertEqual(self.actions(task, "other", True), {"completed_directly", "aborted_by_creator"})
                request = actor("admin")
                request._task_company_admin = True
                request.META["HTTP_X_TASK_ADMINISTRATOR_MODE"] = "1"
                self.assertTrue(can_transfer(task, request))

    def test_unassigned_intervention_submission_is_forbidden_without_writes(self):
        for user, admin in (("other", False), ("admin", True), ("other", True)):
            with self.subTest(user=user, admin=admin):
                task = self.incoming(assignee_user_id="")
                before = TaskItem.objects.values().get(pk=task.pk)
                self.workspace.refresh_from_db()
                revision = self.workspace.revision
                models = (TaskLeaderIntervention, TaskProcessRecord, TaskHistoryLog, TaskMindMapOperation)
                counts = [model.objects.count() for model in models]
                request = actor(user, path=f"/api/task-management/tasks/{task.pk}/process-records",
                    data=self.command(task, "intervention_requested", interventionUserId="leader", contentHtml="<p>请协调</p>"))
                request._task_company_admin = admin
                if admin:
                    request.META["HTTP_X_TASK_ADMINISTRATOR_MODE"] = "1"
                response = api.task_process_records(request, task.pk)
                self.assertEqual(response.status_code, 403, response.content)
                self.assertEqual(json.loads(response.content)["code"], "PROCESS_ACTION_FORBIDDEN")
                self.assertEqual(TaskItem.objects.values().get(pk=task.pk), before)
                self.workspace.refresh_from_db()
                self.assertEqual(self.workspace.revision, revision)
                self.assertEqual([model.objects.count() for model in models], counts)

    def test_intervention_still_supports_department_and_canonical_person_assignments(self):
        department = TaskDepartment.objects.create(name="接收部门", directory_source="custom", is_selectable=True)
        department_task = self.incoming(assignee_user_id="", assignee_department=department)
        person_task = self.incoming(assignee_user_id="")
        TaskAssignee.objects.create(task=person_task, user_id="me", user_name="负责人")
        for task in (department_task, person_task):
            with self.subTest(task=task.pk):
                self.assertIn("intervention_requested", self.actions(task, "other"))
                self.assertIn("intervention_requested", self.actions(task, "admin", True))

    def test_batch_assignment_cannot_bypass_pending_stage_restrictions(self):
        from .node_selection_actions import update_selected_tasks
        task = self.incoming(completion_confirmation_required=True)
        self.accept(task)
        self.step(task, "completed")
        response = update_selected_tasks(actor("me", data={"tasks": [{"id": str(task.pk), "version": task.version}],
            "changes": {"assigneeUserIds": ["other"]}, "revision": str(self.workspace.revision), "orgRevision": 1}))
        self.assertEqual(response.status_code, 403, response.content)
        task.refresh_from_db()
        self.assertEqual(task.assignee_user_id, "me")
        self.assertIn("withdrawn", self.actions(task))

    def test_new_submission_consumes_the_leaders_old_retraction_right(self):
        task = self.incoming(completion_confirmation_required=True)
        self.step(task, "intervention_requested", interventionUserId="leader", contentHtml="<p>请协调</p>")
        self.step(task, "intervention_continued", "leader", expectedInterventionId=str(task.pending_leader_intervention_id), contentHtml="<p>继续</p>")
        self.step(task, "completed")
        self.step(task, "withdrawn", expectedSubmissionId=task.workflow_withdrawal["id"])
        self.assertEqual(self.actions(task, "leader"), set())
        self.assertEqual(task.workflow_withdrawal, {})

    def test_leader_resume_places_pending_task_without_exposing_receivers_map(self):
        from .task_document_workspace import context_document
        task = self.incoming(start_date=self.today + timedelta(days=2))
        self.step(task, "intervention_requested", interventionUserId="leader", contentHtml="<p>请协调</p>")
        result = self.step(task, "intervention_continued", "leader",
            expectedInterventionId=str(task.pending_leader_intervention_id), contentHtml="<p>继续</p>")
        self.assertEqual(api._task_workflow_state(task), "not_started")
        self.assertIsNone(result["placement"])
        self.assertNotIn("maps", result)
        receiver = context_document(actor(), {"scope": "person", "ownerUserId": "me", "kind": "collection"}, self.workspace)
        refs = [row for row in receiver.document["nodes"] if str(row.get("taskId")) == str(task.pk)]
        self.assertEqual(len(refs), 1)
        self.assertEqual(refs[0]["parentId"], receiver.document["rootId"])
        before = receiver.document
        self.step(task, "withdrawn", "leader", expectedSubmissionId=task.workflow_withdrawal["id"])
        self.assertEqual(task.acceptance_state, "pending_acceptance")
        self.step(task, "intervention_continued", "leader",
            expectedInterventionId=str(task.pending_leader_intervention_id), contentHtml="<p>继续</p>")
        receiver.refresh_from_db()
        self.assertEqual(receiver.document, before)

    def test_leader_resume_department_task_places_reference_in_receiving_department(self):
        department = TaskDepartment.objects.create(name="接收部门", directory_source="custom", is_selectable=True)
        task = self.incoming(assignee_user_id="", assignee_department=department)
        self.step(task, "intervention_requested", "other", interventionUserId="leader", contentHtml="<p>请协调</p>")
        self.step(task, "intervention_continued", "leader",
            expectedInterventionId=str(task.pending_leader_intervention_id), contentHtml="<p>继续</p>")
        receiver = TaskMindMapDocument.objects.get(scope="department", department=department, kind="tree")
        refs = [row for row in receiver.document["nodes"] if str(row.get("taskId")) == str(task.pk)]
        self.assertEqual(len(refs), 1)
        self.assertEqual(refs[0]["parentId"], receiver.document["rootId"])

    def test_leader_resume_uses_canonical_receiver_instead_of_stale_scalar(self):
        task = self.incoming(assignee_user_id="leader")
        TaskAssignee.objects.create(task=task, user_id="me", user_name="负责人")
        self.step(task, "intervention_requested", "other", interventionUserId="leader", contentHtml="<p>请协调</p>")
        self.step(task, "intervention_continued", "leader",
            expectedInterventionId=str(task.pending_leader_intervention_id), contentHtml="<p>继续</p>")
        receivers = TaskMindMapDocument.objects.filter(scope="person", kind="collection").exclude(owner_user_id="other")
        self.assertEqual(list(receivers.values_list("owner_user_id", flat=True)), ["me"])

    def test_pending_termination_owner_can_withdraw_but_sender_cannot(self):
        task = self.incoming()
        self.step(task, "abort_requested")
        self.assertEqual(self.actions(task), {"progress", "withdrawn"})
        self.assertEqual(self.actions(task, "other"), {"abort_rejected", "abort_approved", "completed_directly", "intervention_requested", "progress"})
        submission = task.workflow_withdrawal["id"]
        status, _ = self.process(task, "withdrawn", user="other", expectedSubmissionId=submission)
        self.assertEqual(status, 403)
        self.step(task, "withdrawn", expectedSubmissionId=submission)
        self.assertEqual(task.workflow_stage, "processing")
        self.assertEqual(task.acceptance_state, "pending_acceptance")
        self.assertIsNone(task.pending_abandon_record_id)

    def test_withdraw_completion_preserves_manual_dates_content_and_registration(self):
        task = self.incoming(completion_confirmation_required=True)
        self.accept(task)
        self.step(task, "completed")
        submission = task.workflow_withdrawal["id"]
        self.step(task, "progress", contentHtml="<p>补充登记</p>")
        task.content = "修改后的标题"
        task.start_date = self.today + timedelta(days=2)
        task.save(update_fields=["content", "start_date"])
        self.step(task, "withdrawn", expectedSubmissionId=submission)
        self.assertEqual(task.content, "修改后的标题")
        self.assertEqual(api._task_workflow_state(task), "not_started")
        self.assertEqual(task.process_records.filter(action="progress").count(), 1)

    def test_next_handler_consumes_withdrawal_and_stale_ids_fail(self):
        task = self.incoming(completion_confirmation_required=True)
        self.accept(task)
        self.step(task, "completed")
        old = task.workflow_withdrawal["id"]
        self.step(task, "returned", "other")
        self.assertEqual(task.workflow_withdrawal, {})
        self.step(task, "completed")
        status, body = self.process(task, "withdrawn", expectedSubmissionId=old)
        self.assertEqual(status, 409, body)
        self.assertEqual(body["code"], "WORKFLOW_SUBMISSION_STALE")

    def test_leader_termination_can_only_be_withdrawn_by_that_leader(self):
        task = self.incoming()
        self.step(task, "intervention_requested", interventionUserId="leader", contentHtml="<p>请裁定</p>")
        intervention = task.pending_leader_intervention_id
        self.assertEqual(self.actions(task), {"withdrawn", "progress"})
        self.step(task, "intervention_abandoned", "leader", expectedInterventionId=str(intervention), contentHtml="<p>支持终止</p>")
        self.assertEqual(task.pending_action, "terminate")
        self.assertEqual(self.actions(task), {"progress"})
        self.assertEqual(self.actions(task, "leader"), {"withdrawn", "progress"})
        for user in ("me", "other"):
            status, _ = self.process(task, "withdrawn", user=user, expectedSubmissionId=task.workflow_withdrawal["id"])
            self.assertEqual(status, 403)
        self.step(task, "withdrawn", "leader", expectedSubmissionId=task.workflow_withdrawal["id"])
        self.assertEqual(task.pending_leader_intervention_id, intervention)
        self.assertEqual(task.pending_leader_intervention.status, "pending")
        self.assertEqual(task.workflow_stage, "processing")
        self.assertEqual(self.actions(task, "leader"), {"intervention_continued", "intervention_abandoned", "progress"})
        self.step(task, "withdrawn", expectedSubmissionId=task.workflow_withdrawal["id"])
        self.assertIsNone(task.pending_leader_intervention_id)
        self.assertEqual(self.actions(task, "leader"), set())

    def test_leader_continue_from_confirmation_resumes_work_and_retracts_only_decision(self):
        task = self.incoming(completion_confirmation_required=True)
        self.accept(task)
        self.step(task, "completed")
        completion_id = task.workflow_withdrawal["id"]
        self.step(task, "intervention_requested", "other", interventionUserId="leader", contentHtml="<p>需要协助</p>")
        self.assertEqual(self.actions(task), {"progress"})
        self.step(task, "intervention_continued", "leader", expectedInterventionId=str(task.pending_leader_intervention_id), contentHtml="<p>继续处理</p>")
        self.assertEqual(api._task_workflow_state(task), "processing")
        self.assertEqual(task.pending_action, "")
        self.step(task, "withdrawn", "leader", expectedSubmissionId=task.workflow_withdrawal["id"])
        self.assertEqual(api._task_workflow_state(task), "leader_intervention")
        self.step(task, "withdrawn", "other", expectedSubmissionId=task.workflow_withdrawal["id"])
        self.assertEqual(task.pending_action, "complete")
        self.assertEqual(task.workflow_withdrawal["id"], completion_id)

    def test_confirming_leader_termination_ends_the_temporary_read_and_retraction(self):
        task = self.incoming()
        self.step(task, "intervention_requested", interventionUserId="leader", contentHtml="<p>请裁定</p>")
        self.step(task, "intervention_abandoned", "leader", expectedInterventionId=str(task.pending_leader_intervention_id), contentHtml="<p>终止</p>")
        decision = task.workflow_withdrawal["id"]
        self.step(task, "abort_approved", "other", expectedAbandonRequestId=str(task.pending_abandon_record_id))
        self.assertEqual(task.workflow_stage, "terminated")
        status, _ = self.process(task, "withdrawn", user="leader", expectedSubmissionId=decision)
        self.assertEqual(status, 404)

    def test_extension_withdrawal_leaves_required_and_promised_dates_and_is_idempotent(self):
        task = self.incoming()
        required = task.estimated_completion_date
        promised = required + timedelta(days=3)
        self.step(task, "extension_requested", requestedCompletionDate=promised.isoformat())
        extension = task.pending_deadline_extension_id
        payload = self.command(task, "extension_withdrawn", expectedExtensionId=str(extension))
        self.assertEqual(self.process(task, payload=payload)[0], 201)
        self.assertEqual(self.process(task, payload=payload)[0], 200)
        task.refresh_from_db()
        self.assertIsNone(task.pending_deadline_extension_id)
        self.assertEqual(task.estimated_completion_date, required)
        self.assertEqual(task.promised_completion_date, promised)

    def test_personal_task_only_direct_actions_and_reassignment_auto_accepts(self):
        task = self.incoming(created_by_user_id="me", origin_user_id="me")
        self.assertEqual(task.acceptance_state, "accepted")
        self.assertEqual(self.actions(task), {"progress", "completed_directly", "aborted_by_creator"})
        task.assignee_user_id = "other"
        task.save(update_fields=["assignee_user_id"])
        self.assertEqual(task.acceptance_state, "pending_acceptance")
        task.assignee_user_id = "me"
        task.save(update_fields=["assignee_user_id"])
        self.assertEqual(task.acceptance_state, "accepted")

    def test_admin_cannot_edit_register_approve_or_restart_but_can_transfer_and_end(self):
        task = self.incoming(completion_confirmation_required=True)
        req = actor("admin")
        req._task_company_admin = True
        req.META["HTTP_X_TASK_ADMINISTRATOR_MODE"] = "1"
        self.assertFalse(can_edit_task(req, task))
        self.assertTrue(can_transfer(task, req))
        response = self.admin_request(task, patch={"content": "无权修改"})
        self.assertEqual(response.status_code, 403)
        for action in ("progress", "extension_requested", "archived", "accepted"):
            response = self.admin_request(task, action=action)
            self.assertIn(response.status_code, (400, 403))
        response = self.admin_request(task, patch={"assigneeUserIds": ["other"]})
        self.assertEqual(response.status_code, 200, response.content)
        task.refresh_from_db()
        self.assertEqual(task.assignee_user_id, "other")
        response = self.admin_request(task, action="completed_directly")
        self.assertEqual(response.status_code, 201, response.content)
        task.refresh_from_db()
        self.assertEqual(task.workflow_stage, "completed")
        self.assertEqual(self.admin_request(task, action="restarted").status_code, 403)

    def test_admin_is_not_automatically_a_department_sender_or_receiver(self):
        department = TaskDepartment.objects.create(name="接收部门", is_active=True, directory_source="custom", is_selectable=True)
        task = self.incoming(assignee_user_id="", assignee_department=department)
        req = actor("admin")
        req._task_company_admin = True
        self.assertFalse(can_accept_task(req, task))
        task.origin_scope, task.origin_department = "department", department
        self.assertFalse(can_manage_task_lifecycle(req, task))

    def test_structural_admin_cannot_smuggle_content_or_move_document_tasks_through_legacy_api(self):
        task = self.incoming()
        TaskItem.objects.filter(pk=task.pk).update(tree_scope="company")
        task.refresh_from_db()
        response = self.admin_request(task, patch={"parentId": None, "content": "不能借移动改正文"})
        self.assertEqual(response.status_code, 403, response.content)
        response = self.admin_request(task, patch={"parentId": None})
        self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual(json.loads(response.content)["code"], "TASK_NODE_ENDPOINT_REQUIRED")
        request = actor("admin", data={"parentId": None, "version": task.version,
            "revision": str(self.workspace.revision), "orgRevision": 1})
        request._task_company_admin = True
        response = api.task_move(request, task.pk)
        self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual(json.loads(response.content)["code"], "TASK_NODE_ENDPOINT_REQUIRED")
        task.refresh_from_db()
        self.assertEqual(task.content, "延期与介入任务")

    def test_pending_state_rejects_transfer_but_unchanged_assignment_can_be_saved(self):
        task = self.incoming(completion_confirmation_required=True)
        self.accept(task)
        self.step(task, "completed")
        for ids, expected in [(["other"], 403), (["me"], 200)]:
            payload = {"version": task.version, "revision": str(self.workspace.revision), "orgRevision": 1,
                "assigneeUserIds": ids, "content": "保留标题"}
            response = api.task_item(actor("me", method="patch", data=payload), task.pk)
            self.assertEqual(response.status_code, expected, response.content)
            task.refresh_from_db()
        self.assertIn("withdrawn", self.actions(task))

    def test_reassignment_consumes_previous_leader_decision_and_request(self):
        task = self.incoming()
        self.step(task, "intervention_requested", interventionUserId="leader", contentHtml="<p>请协调</p>")
        self.step(task, "intervention_continued", "leader", expectedInterventionId=str(task.pending_leader_intervention_id), contentHtml="<p>继续</p>")
        decision = task.workflow_withdrawal["id"]
        response = api.task_item(actor("other", method="patch", data={"assigneeUserIds": ["other"],
            "version": task.version, "revision": str(self.workspace.revision), "orgRevision": 1}), task.pk)
        self.assertEqual(response.status_code, 200, response.content)
        task.refresh_from_db()
        self.assertEqual(task.workflow_withdrawal, {})
        self.assertEqual(task.acceptance_state, "accepted")
        status, _ = self.process(task, "withdrawn", user="leader", expectedSubmissionId=decision)
        self.assertEqual(status, 404)

    def test_existing_pending_requests_receive_owned_checkpoints_without_task_edits(self):
        import importlib
        from django.apps import apps
        from types import SimpleNamespace
        task = self.incoming(completion_confirmation_required=True)
        self.accept(task)
        self.step(task, "completed")
        self.step(task, "intervention_requested", "other", interventionUserId="leader", contentHtml="<p>请协调</p>")
        expected = task.workflow_withdrawal
        TaskItem.objects.filter(pk=task.pk).update(workflow_withdrawal={})
        seed = importlib.import_module("task_management_api.migrations.0091_workflow_submission_withdrawal").seed_pending_submissions
        before = TaskItem.objects.values().get(pk=task.pk)
        seed(apps, SimpleNamespace(connection=connection))
        task.refresh_from_db()
        self.assertEqual(task.workflow_withdrawal, expected)
        after = TaskItem.objects.values().get(pk=task.pk)
        for key in before.keys() - {"workflow_withdrawal"}:
            self.assertEqual(after[key], before[key], key)
        seed(apps, SimpleNamespace(connection=connection))
        task.refresh_from_db()
        self.assertEqual(task.workflow_withdrawal, expected)


@skipUnless(connection.vendor == "postgresql", "PostgreSQL row-lock verification")
class TaskWithdrawalConcurrencyTests(DocumentFixture, TransactionTestCase):
    incoming = fixture.TaskDeadlineWorkflowTests.incoming
    command = fixture.TaskDeadlineWorkflowTests.command
    process = fixture.TaskDeadlineWorkflowTests.process
    accept = fixture.TaskDeadlineWorkflowTests.accept
    step = TaskWorkflowPolicyTests.step

    def setUp(self):
        super().setUp()
        self.directory[1].append({"userId": "leader", "name": "主管", "status": "active", "accountStatus": "enabled"})
        self.today = timezone.localdate()

    def race(self, task, requests):
        barrier = Barrier(len(requests))
        def run(entry):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                user, payload = entry
                return self.process(task, user=user, payload=payload)
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=len(requests)) as executor:
            return list(executor.map(run, requests))

    def test_confirm_and_withdraw_have_exactly_one_winner(self):
        task = self.incoming(completion_confirmation_required=True)
        self.accept(task)
        self.step(task, "completed")
        withdraw = self.command(task, "withdrawn", expectedSubmissionId=task.workflow_withdrawal["id"])
        confirm = self.command(task, "archived")
        result = self.race(task, [("me", withdraw), ("other", confirm)])
        self.assertEqual(sorted(status for status, _ in result), [201, 409], result)
        task.refresh_from_db()
        self.assertIn(task.workflow_stage, {"processing", "completed"})
        self.assertEqual(task.process_records.filter(action__in=["withdrawn", "archived"]).count(), 1)

    def test_same_withdrawal_retry_restores_once(self):
        task = self.incoming()
        self.step(task, "abort_requested")
        payload = self.command(task, "withdrawn", expectedSubmissionId=task.workflow_withdrawal["id"])
        result = self.race(task, [("me", payload), ("me", payload)])
        self.assertEqual(sorted(status for status, _ in result), [200, 201], result)
        self.assertEqual(task.process_records.filter(action="withdrawn").count(), 1)

    def test_leader_decision_and_request_withdrawal_have_one_winner(self):
        task = self.incoming()
        self.step(task, "intervention_requested", interventionUserId="leader", contentHtml="<p>请裁定</p>")
        withdraw = self.command(task, "withdrawn", expectedSubmissionId=task.workflow_withdrawal["id"])
        decision = self.command(task, "intervention_abandoned", expectedInterventionId=str(task.pending_leader_intervention_id),
            contentHtml="<p>支持终止</p>")
        result = self.race(task, [("me", withdraw), ("leader", decision)])
        self.assertEqual(sum(status == 201 for status, _ in result), 1, result)
        self.assertTrue(all(status in {201, 404, 409} for status, _ in result), result)
        self.assertEqual(task.process_records.filter(action__in=["withdrawn", "intervention_abandoned"]).count(), 1)
