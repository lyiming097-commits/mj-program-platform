"""Administrator powers require explicit mode; business roles never stack."""
import json
from itertools import product

from django.test import TestCase
from django.utils import timezone

from . import task_views as api
from .models import TaskItem, TaskMindMapOperation, TaskProcessRecord, TaskHistoryLog
from .task_permissions import can_view_task, can_edit_task
from .task_workflow_policy import roles, can_transfer
from .test_task_document_safety import DocumentFixture, actor
from .test_task_deadline_workflow import TaskDeadlineWorkflowTests


class TaskAdministratorModeTests(DocumentFixture, TestCase):
    incoming = TaskDeadlineWorkflowTests.incoming
    command = TaskDeadlineWorkflowTests.command
    process = TaskDeadlineWorkflowTests.process
    accept = TaskDeadlineWorkflowTests.accept

    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()
        self.directory[1].append({"userId": "leader", "name": "领导", "status": "active", "accountStatus": "enabled"})

    def request(self, user="me", *, admin=False, mode=False, method="post", data=None):
        request = actor(user, method=method, data=data)
        request._task_company_admin = admin
        if mode:
            request.META["HTTP_X_TASK_ADMINISTRATOR_MODE"] = "1"
        return request

    def test_all_eight_identities_in_both_modes(self):
        for sender, receiver, admin in product((False, True), repeat=3):
            task = self.incoming(created_by_user_id="me" if sender else "other",
                assignee_user_id="me" if receiver else "leader")
            normal = self.request(admin=admin)
            selected = self.request(admin=admin, mode=True)
            with self.subTest(sender=sender, receiver=receiver, admin=admin):
                self.assertEqual(roles(task, normal), (sender, receiver, False))
                self.assertEqual(roles(task, selected), (False, False, True) if admin else (sender, receiver, False))
                ordinary = set(api._available_task_process_actions(task, normal))
                self.assertEqual("progress" in ordinary, sender or receiver)
                elevated = set(api._available_task_process_actions(task, selected))
                if admin:
                    expected = {"completed_directly", "aborted_by_creator"}
                    if not sender or not receiver:
                        expected.add("intervention_requested")
                    self.assertEqual(elevated, expected)
                    self.assertTrue(can_transfer(task, selected))
                else:
                    self.assertEqual(elevated, ordinary, "A forged mode must not grant administrator powers")
                self.assertEqual(can_view_task(normal, task), can_view_task(selected, task))
                self.assertEqual(can_edit_task(normal, task), can_edit_task(selected, task))

    def test_default_off_and_forged_mode_cannot_execute_admin_commands(self):
        task = self.incoming()
        for admin, mode, action in ((True, False, "completed_directly"), (True, False, "aborted_by_creator"),
                (False, True, "completed_directly"), (False, True, "aborted_by_creator")):
            before = TaskItem.objects.values().get(pk=task.pk)
            counts = [model.objects.count() for model in (TaskMindMapOperation, TaskProcessRecord, TaskHistoryLog)]
            request = self.request(admin=admin, mode=mode, data=self.command(task, action))
            response = api.task_process_records(request, task.pk)
            self.assertEqual(response.status_code, 403, response.content)
            self.assertEqual(TaskItem.objects.values().get(pk=task.pk), before)
            self.assertEqual([model.objects.count() for model in (TaskMindMapOperation, TaskProcessRecord, TaskHistoryLog)], counts)

    def test_administrator_receiver_must_exit_mode_to_accept_or_register(self):
        task = self.incoming()
        for action in ("accepted", "progress", "abort_requested", "extension_requested"):
            response = api.task_process_records(self.request(admin=True, mode=True,
                data=self.command(task, action, contentHtml="<p>处理说明</p>",
                    expectedCompletionDate=task.estimated_completion_date.isoformat(),
                    requestedCompletionDate=task.estimated_completion_date.isoformat())), task.pk)
            self.assertEqual(response.status_code, 403, response.content)
        response = api.task_process_records(self.request(admin=True, data=self.command(task, "accepted",
            expectedCompletionDate=task.estimated_completion_date.isoformat())), task.pk)
        self.assertEqual(response.status_code, 201, response.content)

    def test_transfer_requires_mode_for_single_and_batch_endpoints(self):
        from .node_selection_actions import update_selected_tasks
        task = self.incoming()
        for batch in (False, True):
            for mode in (False, True):
                payload = {"revision": str(self.workspace.revision), "orgRevision": 1}
                payload.update({"tasks": [{"id": str(task.pk), "version": task.version}],
                    "changes": {"assigneeUserIds": ["other"]}} if batch else
                    {"version": task.version, "assigneeUserIds": ["other"]})
                request = self.request("leader", admin=True, mode=mode, method="post" if batch else "patch", data=payload)
                response = update_selected_tasks(request) if batch else api.task_item(request, task.pk)
                self.assertEqual(response.status_code, 200 if mode else 403, response.content)
                task.refresh_from_db()
                self.workspace.refresh_from_db()
                if mode:
                    task = self.incoming()

    def test_admin_mode_does_not_include_assigned_leaders_decision_or_retraction(self):
        task = self.incoming()
        status, body = self.process(task, "intervention_requested", interventionUserId="leader", contentHtml="<p>请协调</p>")
        self.assertEqual(status, 201, body)
        task.refresh_from_db()
        regular = self.request("leader", admin=True)
        admin = self.request("leader", admin=True, mode=True)
        self.assertIn("intervention_continued", api._available_task_process_actions(task, regular))
        self.assertNotIn("intervention_continued", api._available_task_process_actions(task, admin))
        status, body = self.process(task, "intervention_continued", user="leader",
            expectedInterventionId=str(task.pending_leader_intervention_id), contentHtml="<p>支持继续</p>")
        self.assertEqual(status, 201, body)
        task.refresh_from_db()
        self.assertIn("withdrawn", api._available_task_process_actions(task, regular))
        self.assertNotIn("withdrawn", api._available_task_process_actions(task, admin))

    def test_serializer_marks_both_list_and_detail_permissions(self):
        task = self.incoming()
        for mode in (False, True):
            request = self.request(admin=True, mode=mode)
            for include_details in (False, True):
                result = api._serialize_task(task, request, workspace=self.workspace, include_details=include_details)
                self.assertEqual(result["taskAdministratorMode"], mode)
                self.assertEqual("progress" in result["availableProcessActions"], not mode)
