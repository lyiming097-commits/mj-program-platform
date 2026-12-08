import json
import importlib
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.apps import apps as django_apps
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, TestCase, TransactionTestCase, override_settings

from . import views
from .models import (
    RewardApplication,
    RewardApprovalTask,
    RewardAttachment,
    RewardHistory,
    RewardMaterialRevision,
    RewardProcessRecord,
)
from .rich_text import sanitize_rich_text


EMPLOYEES = [
    {"userId": "creator", "name": "申请人", "rawName": "申请人", "departmentIds": ["1"], "departments": [{"deptId": "1", "name": "项目部"}]},
    {"userId": "recipient", "name": "奖励对象", "rawName": "奖励对象", "departmentIds": ["2"], "departments": [{"deptId": "2", "name": "技术部"}]},
    {"userId": "approver", "name": "审批人甲", "rawName": "审批人甲", "departmentIds": ["3"], "departments": [{"deptId": "3", "name": "管理部"}]},
    {"userId": "approver2", "name": "审批人乙", "rawName": "审批人乙", "departmentIds": ["3"], "departments": [{"deptId": "3", "name": "管理部"}]},
    {"userId": "approver3", "name": "审批人丙", "rawName": "审批人丙", "departmentIds": ["4"], "departments": [{"deptId": "4", "name": "财务部"}]},
    {"userId": "executor", "name": "执行人甲", "rawName": "执行人甲", "departmentIds": ["5"], "departments": [{"deptId": "5", "name": "行政部"}]},
    {"userId": "executor2", "name": "执行人乙", "rawName": "执行人乙", "departmentIds": ["5"], "departments": [{"deptId": "5", "name": "行政部"}]},
    {"userId": "other", "name": "其他员工", "rawName": "其他员工", "departmentIds": ["6"], "departments": [{"deptId": "6", "name": "市场部"}]},
]


class RewardRichTextTests(TestCase):
    def test_sanitizes_markup_and_preserves_allowed_inline_image(self):
        safe_html, plain_text = sanitize_rich_text(
            '<p onclick="steal()">奖励说明<script>alert(1)</script><img src="data:image/png;base64,AAAA" onerror="steal()"></p>',
            field_label="奖励说明",
        )
        self.assertIn("奖励说明", plain_text)
        self.assertIn('src="data:image/png;base64,AAAA"', safe_html)
        self.assertNotIn("script", safe_html.lower())
        self.assertNotIn("onclick", safe_html.lower())

    def test_rejects_oversized_inline_image(self):
        with patch("reward_api.rich_text.MAX_INLINE_IMAGE_DATA_URL_LENGTH", 48), self.assertRaises(ValueError):
            sanitize_rich_text(f'<img src="data:image/png;base64,{"A" * 64}">', field_label="执行说明")


class RewardApiTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.permission_patcher = patch.object(
            views,
            "get_request_app_permission",
            side_effect=lambda request: "admin" if request.auth_user_id == "admin" else "user",
        )
        self.org_patcher = patch.object(views, "get_auth_organization_snapshot", return_value=([], EMPLOYEES, 7))
        self.permission_patcher.start()
        self.org_patcher.start()
        self.addCleanup(self.permission_patcher.stop)
        self.addCleanup(self.org_patcher.stop)

    def request(self, method, path, payload=None, *, user="creator"):
        kwargs = {}
        if payload is not None:
            kwargs.update(data=json.dumps(payload), content_type="application/json")
        request = getattr(self.factory, method.lower())(path, **kwargs)
        request.auth_user_id = user
        request.auth_user_name = next((row["name"] for row in EMPLOYEES if row["userId"] == user), "系统管理员")
        request.auth_actor_user_id = user
        request.auth_actor_name = request.auth_user_name
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = user == "admin"
        return request

    def multipart_request(self, path, payload, *, user="creator", video=None, attachments=None):
        data = {"payload": json.dumps(payload)}
        if video is not None:
            data["video"] = video
        if attachments:
            data["attachments"] = list(attachments)
        request = self.factory.post(path, data)
        request.auth_user_id = user
        request.auth_user_name = next((row["name"] for row in EMPLOYEES if row["userId"] == user), "系统管理员")
        request.auth_actor_user_id = user
        request.auth_actor_name = request.auth_user_name
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = user == "admin"
        return request

    @staticmethod
    def data(response):
        return json.loads(response.content.decode("utf-8"))

    def create_payload(self, **overrides):
        payload = {
            "title": "现场联调贡献奖励",
            "urgency": "urgent",
            "recipientUserId": "recipient",
            "approverUserId": "approver",
            "executorUserId": "executor",
            "rewardContentHtml": "<p>现场联调贡献</p>",
            "applicationNoteHtml": "<p>主动完成现场联调<script>alert(1)</script></p>",
            "orgRevision": "7",
        }
        payload.update(overrides)
        return payload

    def create_application(self, **overrides):
        response = views.reward_applications(self.request("post", "/api/reward/applications", self.create_payload(**overrides)))
        self.assertEqual(response.status_code, 201, self.data(response))
        return RewardApplication.objects.get(pk=self.data(response)["item"]["id"])

    def action(self, application, action, payload=None, *, user):
        application.refresh_from_db()
        body = {
            "action": action,
            "expectedWorkflowState": application.workflow_state,
            "expectedUpdatedAt": application.updated_at.isoformat(),
            **(payload or {}),
        }
        return views.reward_application_actions(
            self.request("post", f"/api/reward/applications/{application.pk}/actions", body, user=user),
            application.pk,
        )

    def initial_task(self, application):
        return RewardApprovalTask.objects.get(application=application, source=RewardApprovalTask.SOURCE_INITIAL)

    def approve_initial(self, application, *, user="approver"):
        return self.action(application, "approve", {"approvalTaskId": self.initial_task(application).pk}, user=user)

    def test_create_uses_session_identity_and_creates_initial_snapshots(self):
        application = self.create_application()
        self.assertEqual(application.creator_user_id, "creator")
        self.assertEqual(application.recipient_name, "奖励对象")
        self.assertEqual(application.executor_name, "执行人甲")
        self.assertNotIn("script", application.application_note_html)
        self.assertEqual(application.reward_content_text, "现场联调贡献")
        self.assertEqual(application.application_note_text, "主动完成现场联调")
        self.assertEqual(self.initial_task(application).approver_name, "审批人甲")
        revision = RewardMaterialRevision.objects.get(application=application)
        self.assertEqual(revision.version, 1)
        self.assertEqual(revision.reward_content_text, application.reward_content_text)
        self.assertEqual(revision.application_note_text, application.application_note_text)
        self.assertEqual(application.process_records.get().action, RewardProcessRecord.ACTION_CREATED)
        self.assertEqual(application.process_records.get().get_action_display(), "提交材料")
        self.assertEqual(application.history_entries.get().action, RewardHistory.ACTION_CREATE)

    def test_reward_content_and_application_note_are_both_required_and_serialized_separately(self):
        for missing_field, expected_message in [
            ("rewardContentHtml", "奖励内容不能为空"),
            ("applicationNoteHtml", "申请说明不能为空"),
        ]:
            payload = self.create_payload()
            payload.pop(missing_field)
            response = views.reward_applications(self.request("post", "/api/reward/applications", payload))
            self.assertEqual(response.status_code, 400)
            self.assertEqual(self.data(response)["code"], "INVALID_APPLICATION")
            self.assertEqual(self.data(response)["error"], expected_message)

        application = self.create_application()
        response = views.reward_application(
            self.request("get", f"/api/reward/applications/{application.pk}"), application.pk,
        )
        item = self.data(response)["item"]
        self.assertEqual(item["rewardContentText"], "现场联调贡献")
        self.assertEqual(item["applicationNoteText"], "主动完成现场联调")
        self.assertNotIn("rewardDescriptionHtml", item)

    def test_roles_may_overlap(self):
        application = self.create_application(
            recipientUserId="creator",
            approverUserId="creator",
            executorUserId="creator",
        )
        self.assertEqual(application.recipient_user_id, "creator")
        self.assertEqual(application.executor_user_id, "creator")
        self.assertEqual(self.initial_task(application).approver_user_id, "creator")

    def test_related_people_can_view_but_other_employee_cannot(self):
        application = self.create_application()
        for user in ["recipient", "approver", "executor"]:
            response = views.reward_application(self.request("get", f"/api/reward/applications/{application.pk}", user=user), application.pk)
            self.assertEqual(response.status_code, 200)
        response = views.reward_application(self.request("get", f"/api/reward/applications/{application.pk}", user="other"), application.pk)
        self.assertEqual(response.status_code, 403)

    def test_action_row_lock_targets_application_only(self):
        queryset = views._action_application_queryset()
        self.assertTrue(queryset.query.select_for_update)
        self.assertEqual(queryset.query.select_for_update_of, ("self",))

    def test_parallel_approval_and_approve_while_adding(self):
        application = self.create_application()
        response = self.action(application, "approve_and_add_approver", {
            "approvalTaskId": self.initial_task(application).pk,
            "approverUserId": "approver2",
            "contentHtml": "<p>需要乙会签</p>",
            "orgRevision": "7",
        }, user="approver")
        self.assertEqual(response.status_code, 200, self.data(response))
        application.refresh_from_db()
        self.assertEqual(application.workflow_state, RewardApplication.STATE_APPROVAL)
        self.assertEqual(self.initial_task(application).status, RewardApprovalTask.STATUS_APPROVED)
        second = RewardApprovalTask.objects.get(application=application, approver_user_id="approver2")
        self.assertEqual(second.status, RewardApprovalTask.STATUS_PENDING)

        response = self.action(application, "approve", {"approvalTaskId": second.pk}, user="approver2")
        self.assertEqual(response.status_code, 200, self.data(response))
        application.refresh_from_db()
        self.assertEqual(application.workflow_state, RewardApplication.STATE_EXECUTION)

    def test_material_return_resets_only_returner_and_preserves_approved_version(self):
        application = self.create_application()
        first = self.initial_task(application)
        self.action(application, "approve_and_add_approver", {
            "approvalTaskId": first.pk,
            "approverUserId": "approver2",
            "contentHtml": "<p>增加乙</p>",
            "orgRevision": "7",
        }, user="approver")
        third = RewardApprovalTask.objects.create(
            application=application,
            approver_user_id="approver3",
            approver_name="审批人丙",
            source=RewardApprovalTask.SOURCE_APPROVER,
        )
        second = RewardApprovalTask.objects.get(application=application, approver_user_id="approver2")
        response = self.action(application, "return_materials", {
            "approvalTaskId": second.pk,
            "contentHtml": "<p>缺少验收依据</p>",
        }, user="approver2")
        self.assertEqual(response.status_code, 200)
        application.refresh_from_db()
        self.assertEqual(application.workflow_state, RewardApplication.STATE_MATERIAL_REVISION)

        response = self.action(application, "resubmit_materials", {
            "title": "补充后的奖励申请",
            "urgency": "normal",
            "categoryId": None,
            "rewardContentHtml": "<p>补充现场奖励内容</p>",
            "applicationNoteHtml": "<p>已补充验收依据</p>",
            "videoMode": "keep",
        }, user="creator")
        self.assertEqual(response.status_code, 200, self.data(response))
        application.refresh_from_db()
        first.refresh_from_db()
        second.refresh_from_db()
        third.refresh_from_db()
        self.assertEqual(application.material_version, 2)
        self.assertEqual(application.approval_round, 2)
        self.assertEqual(application.workflow_state, RewardApplication.STATE_APPROVAL)
        self.assertEqual(first.status, RewardApprovalTask.STATUS_APPROVED)
        self.assertEqual(first.approved_material_version, 1)
        self.assertEqual(second.status, RewardApprovalTask.STATUS_PENDING)
        self.assertEqual(third.status, RewardApprovalTask.STATUS_PENDING)
        self.assertEqual(application.material_revisions.count(), 2)
        revision = application.material_revisions.get(version=2)
        self.assertEqual(revision.reward_content_text, "补充现场奖励内容")
        self.assertEqual(revision.application_note_text, "已补充验收依据")
        history = application.history_entries.filter(action=RewardHistory.ACTION_UPDATE).first()
        self.assertEqual(history.before_values["rewardContentText"], "现场联调贡献")
        self.assertEqual(history.after_values["rewardContentText"], "补充现场奖励内容")
        self.assertEqual(history.before_values["applicationNoteText"], "主动完成现场联调")
        self.assertEqual(history.after_values["applicationNoteText"], "已补充验收依据")

    def test_approval_rejection_is_terminal_and_requires_reason(self):
        application = self.create_application()
        task_id = self.initial_task(application).pk
        missing = self.action(application, "reject", {"approvalTaskId": task_id, "contentHtml": ""}, user="approver")
        self.assertEqual(missing.status_code, 400)
        response = self.action(application, "reject", {"approvalTaskId": task_id, "contentHtml": "<p>不符合奖励要求</p>"}, user="approver")
        self.assertEqual(response.status_code, 200)
        application.refresh_from_db()
        self.assertEqual(application.workflow_state, RewardApplication.STATE_REJECTED)
        self.assertIsNotNone(application.rejected_at)

    def test_executor_can_request_extra_approval_without_resetting_previous_results(self):
        application = self.create_application()
        self.approve_initial(application)
        response = self.action(application, "request_additional_approval", {
            "approverUserId": "approver2",
            "contentHtml": "<p>金额权限需要补审</p>",
            "orgRevision": "7",
        }, user="executor")
        self.assertEqual(response.status_code, 200, self.data(response))
        application.refresh_from_db()
        self.assertEqual(application.workflow_state, RewardApplication.STATE_APPROVAL)
        self.assertEqual(self.initial_task(application).status, RewardApprovalTask.STATUS_APPROVED)
        second = RewardApprovalTask.objects.get(application=application, approver_user_id="approver2")
        self.action(application, "approve", {"approvalTaskId": second.pk}, user="approver2")
        application.refresh_from_db()
        self.assertEqual(application.workflow_state, RewardApplication.STATE_EXECUTION)
        self.assertEqual(application.executor_user_id, "executor")

    def test_duplicate_approver_is_rejected(self):
        application = self.create_application()
        self.approve_initial(application)
        response = self.action(application, "request_additional_approval", {
            "approverUserId": "approver",
            "contentHtml": "<p>重复补审</p>",
            "orgRevision": "7",
        }, user="executor")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.data(response)["code"], "INVALID_PROCESS_ACTION")

    def test_transfer_execute_return_and_confirm_flow(self):
        application = self.create_application()
        self.approve_initial(application)
        response = self.action(application, "transfer_execution", {
            "executorUserId": "executor2",
            "contentHtml": "<p>由乙负责发放</p>",
            "orgRevision": "7",
        }, user="executor")
        self.assertEqual(response.status_code, 200)
        application.refresh_from_db()
        self.assertEqual(application.executor_user_id, "executor2")

        response = self.action(application, "complete_execution", {"contentHtml": "<p>奖励已发放</p>"}, user="executor2")
        self.assertEqual(response.status_code, 200)
        application.refresh_from_db()
        self.assertEqual(application.workflow_state, RewardApplication.STATE_CONFIRMATION)

        response = self.action(application, "return_to_execution", {"contentHtml": "<p>尚未到账</p>"}, user="recipient")
        self.assertEqual(response.status_code, 200)
        application.refresh_from_db()
        self.assertEqual(application.workflow_state, RewardApplication.STATE_EXECUTION)
        self.assertEqual(application.execution_round, 2)

        self.action(application, "complete_execution", {"contentHtml": "<p>重新核验并发放</p>"}, user="executor2")
        response = self.action(application, "confirm_implementation", {"contentHtml": "<p>确认到账</p>"}, user="recipient")
        self.assertEqual(response.status_code, 200)
        application.refresh_from_db()
        self.assertEqual(application.workflow_state, RewardApplication.STATE_COMPLETED)
        self.assertIsNotNone(application.completed_at)

    def test_execution_completion_requires_explanation_and_recipient_owns_confirmation(self):
        application = self.create_application()
        self.approve_initial(application)
        missing = self.action(application, "complete_execution", {"contentHtml": ""}, user="executor")
        self.assertEqual(missing.status_code, 400)
        completed = self.action(application, "complete_execution", {"contentHtml": "<p>已完成奖励发放</p>"}, user="executor")
        self.assertEqual(completed.status_code, 200)
        forbidden = self.action(application, "confirm_implementation", {}, user="creator")
        self.assertEqual(forbidden.status_code, 403)
        confirmed = self.action(application, "confirm_implementation", {}, user="recipient")
        self.assertEqual(confirmed.status_code, 200)

    def test_admin_can_explicitly_act_for_approval_task(self):
        application = self.create_application()
        task = self.initial_task(application)
        response = self.action(application, "approve", {"approvalTaskId": task.pk}, user="admin")
        self.assertEqual(response.status_code, 200, self.data(response))
        task.refresh_from_db()
        self.assertEqual(task.decision_actor_user_id, "admin")
        record = application.process_records.get(action=RewardProcessRecord.ACTION_APPROVED)
        self.assertEqual(record.data["actingFor"]["userId"], "approver")

    def test_admin_proxy_actions_record_role_and_preserve_former_executor_visibility(self):
        application = self.create_application()
        self.approve_initial(application)

        application.refresh_from_db()
        admin_detail = views.reward_application(
            self.request("get", f"/api/reward/applications/{application.pk}", user="admin"),
            application.pk,
        )
        transfer_action = next(
            row for row in self.data(admin_detail)["item"]["availableActions"]
            if row["action"] == "transfer_execution"
        )
        self.assertEqual(transfer_action["actingFor"]["userId"], "executor")

        response = self.action(application, "transfer_execution", {
            "executorUserId": "executor2",
            "contentHtml": "<p>管理员代原执行人转交</p>",
            "orgRevision": "7",
        }, user="admin")
        self.assertEqual(response.status_code, 200, self.data(response))
        transfer_record = application.process_records.get(action=RewardProcessRecord.ACTION_EXECUTOR_TRANSFERRED)
        self.assertEqual(transfer_record.data["actingFor"]["userId"], "executor")

        former_executor_detail = views.reward_application(
            self.request("get", f"/api/reward/applications/{application.pk}", user="executor"),
            application.pk,
        )
        self.assertEqual(former_executor_detail.status_code, 200)

        response = self.action(application, "complete_execution", {
            "contentHtml": "<p>管理员代执行完成</p>",
        }, user="admin")
        self.assertEqual(response.status_code, 200, self.data(response))
        execution_record = application.process_records.get(action=RewardProcessRecord.ACTION_EXECUTION_COMPLETED)
        self.assertEqual(execution_record.data["actingFor"]["userId"], "executor2")

        response = self.action(application, "confirm_implementation", {}, user="admin")
        self.assertEqual(response.status_code, 200, self.data(response))
        confirmation_record = application.process_records.get(action=RewardProcessRecord.ACTION_IMPLEMENTATION_CONFIRMED)
        self.assertEqual(confirmation_record.data["actingFor"]["userId"], "recipient")

    def test_stale_action_returns_latest_record(self):
        application = self.create_application()
        task = self.initial_task(application)
        request = self.request("post", f"/api/reward/applications/{application.pk}/actions", {
            "action": "approve",
            "approvalTaskId": task.pk,
            "expectedWorkflowState": "approval",
            "expectedUpdatedAt": "2020-01-01T00:00:00+00:00",
        }, user="approver")
        response = views.reward_application_actions(request, application.pk)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.data(response)["code"], "WORKFLOW_STATE_CHANGED")
        self.assertEqual(self.data(response)["item"]["id"], application.pk)

    def test_list_todo_handler_filter_and_counts_use_new_states(self):
        approval = self.create_application(title="待审批")
        execution = self.create_application(title="待执行")
        self.approve_initial(execution)
        response = views.reward_applications(self.request("get", "/api/reward/applications?scope=todo", user="approver"))
        payload = self.data(response)
        self.assertEqual(payload["total"], 1)
        self.assertEqual(payload["items"][0]["id"], approval.pk)

        response = views.reward_applications(self.request("get", "/api/reward/applications?scope=all&workflowState=execution", user="admin"))
        payload = self.data(response)
        self.assertEqual(payload["total"], 1)
        self.assertEqual(payload["items"][0]["id"], execution.pk)
        self.assertEqual(payload["workflowCounts"][RewardApplication.STATE_APPROVAL], 1)
        self.assertEqual(payload["workflowCounts"][RewardApplication.STATE_EXECUTION], 1)

        response = views.reward_applications(self.request("get", "/api/reward/applications?scope=all&handlerUserId=executor", user="admin"))
        payload = self.data(response)
        self.assertEqual(payload["total"], 1)
        self.assertEqual(payload["items"][0]["id"], execution.pk)

    def test_search_and_list_summary_cover_both_material_text_fields(self):
        content_match = self.create_application(
            title="现场奖励",
            rewardContentHtml="<p>突出贡献奖</p>",
            applicationNoteHtml="<p>常规说明</p>",
        )
        note_match = self.create_application(
            title="项目奖励",
            rewardContentHtml="<p>常规奖励</p>",
            applicationNoteHtml="<p>验收报告编号 A-2026</p>",
        )
        content_response = views.reward_applications(
            self.request("get", "/api/reward/applications?scope=all&keyword=突出贡献奖", user="admin"),
        )
        self.assertEqual([row["id"] for row in self.data(content_response)["items"]], [content_match.pk])
        self.assertEqual(self.data(content_response)["items"][0]["rewardContentText"], "突出贡献奖")
        note_response = views.reward_applications(
            self.request("get", "/api/reward/applications?scope=all&keyword=A-2026", user="admin"),
        )
        self.assertEqual([row["id"] for row in self.data(note_response)["items"]], [note_match.pk])

    def test_multipart_create_validates_and_stores_video(self):
        with tempfile.TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            video = SimpleUploadedFile("evidence.mp4", b"video-bytes", content_type="video/mp4")
            request = self.multipart_request("/api/reward/applications", self.create_payload(), video=video)
            response = views.reward_applications(request)
            self.assertEqual(response.status_code, 201, self.data(response))
            application = RewardApplication.objects.get(pk=self.data(response)["item"]["id"])
            self.assertEqual(RewardAttachment.objects.filter(application=application).count(), 1)
            revision = application.material_revisions.get()
            self.assertEqual(revision.video_metadata["originalName"], "evidence.mp4")
            self.assertEqual(revision.attachments.get().original_name, "evidence.mp4")

    def test_multipart_material_resubmission_replaces_video_and_snapshots_metadata(self):
        with tempfile.TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            original = SimpleUploadedFile("original.mp4", b"original-video", content_type="video/mp4")
            created = views.reward_applications(self.multipart_request("/api/reward/applications", self.create_payload(), video=original))
            application = RewardApplication.objects.get(pk=self.data(created)["item"]["id"])
            task = self.initial_task(application)
            self.action(application, "return_materials", {
                "approvalTaskId": task.pk,
                "contentHtml": "<p>请补充并替换视频</p>",
            }, user="approver")
            application.refresh_from_db()
            replacement = SimpleUploadedFile("replacement.webm", b"replacement-video", content_type="video/webm")
            payload = {
                "action": "resubmit_materials",
                "expectedWorkflowState": application.workflow_state,
                "expectedUpdatedAt": application.updated_at.isoformat(),
                "title": "补充视频后的申请",
                "categoryId": None,
                "urgency": "normal",
                "rewardContentHtml": "<p>现场奖励内容</p>",
                "applicationNoteHtml": "<p>材料和视频均已补充</p>",
                "videoMode": "replace",
            }
            request = self.multipart_request(
                f"/api/reward/applications/{application.pk}/actions",
                payload,
                video=replacement,
            )
            response = views.reward_application_actions(request, application.pk)
            self.assertEqual(response.status_code, 200, self.data(response))
            application.refresh_from_db()
            first_revision = application.material_revisions.get(version=1)
            second_revision = application.material_revisions.get(version=2)
            self.assertEqual(first_revision.attachments.get().original_name, "original.mp4")
            self.assertEqual(second_revision.attachments.get().original_name, "replacement.webm")
            self.assertEqual(second_revision.video_metadata["originalName"], "replacement.webm")
            self.assertEqual(self.data(response)["item"]["attachments"][0]["originalName"], "replacement.webm")

    def test_material_resubmission_removes_new_video_when_database_work_rolls_back(self):
        with tempfile.TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            original = SimpleUploadedFile("original.mp4", b"original-video", content_type="video/mp4")
            created = views.reward_applications(
                self.multipart_request("/api/reward/applications", self.create_payload(), video=original)
            )
            application = RewardApplication.objects.get(pk=self.data(created)["item"]["id"])
            old_attachment = application.attachments.get()
            old_path = Path(old_attachment.file.path)
            self.action(application, "return_materials", {
                "approvalTaskId": self.initial_task(application).pk,
                "contentHtml": "<p>请替换视频</p>",
            }, user="approver")
            application.refresh_from_db()
            replacement = SimpleUploadedFile("replacement.webm", b"replacement-video", content_type="video/webm")
            payload = {
                "action": "resubmit_materials",
                "expectedWorkflowState": application.workflow_state,
                "expectedUpdatedAt": application.updated_at.isoformat(),
                "title": "替换视频后触发回滚",
                "categoryId": None,
                "urgency": "normal",
                "rewardContentHtml": "<p>现场奖励内容</p>",
                "applicationNoteHtml": "<p>补充材料</p>",
                "videoMode": "replace",
            }
            request = self.multipart_request(
                f"/api/reward/applications/{application.pk}/actions",
                payload,
                video=replacement,
            )
            with patch.object(views, "_create_process_record", side_effect=RuntimeError("forced rollback")):
                with self.assertRaisesRegex(RuntimeError, "forced rollback"):
                    views.reward_application_actions(request, application.pk)

            application.refresh_from_db()
            self.assertEqual(application.workflow_state, RewardApplication.STATE_MATERIAL_REVISION)
            self.assertEqual(application.attachments.get().original_name, "original.mp4")
            self.assertEqual([path for path in Path(media_root).rglob("*") if path.is_file()], [old_path])
            old_attachment.file.delete(save=False)

    def test_multiple_attachments_are_versioned_when_materials_are_resubmitted(self):
        with tempfile.TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            first = SimpleUploadedFile("acceptance.pdf", b"first-file", content_type="application/pdf")
            removed = SimpleUploadedFile(
                "details.docx",
                b"second-file",
                content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
            created = views.reward_applications(self.multipart_request(
                "/api/reward/applications",
                self.create_payload(),
                attachments=[first, removed],
            ))
            self.assertEqual(created.status_code, 201, self.data(created))
            application = RewardApplication.objects.get(pk=self.data(created)["item"]["id"])
            revision_one = application.material_revisions.get(version=1)
            first_attachment = revision_one.attachments.get(original_name="acceptance.pdf")
            self.assertCountEqual(
                revision_one.attachments.values_list("original_name", flat=True),
                ["acceptance.pdf", "details.docx"],
            )

            self.action(application, "return_materials", {
                "approvalTaskId": self.initial_task(application).pk,
                "contentHtml": "<p>请补充表格</p>",
            }, user="approver")
            application.refresh_from_db()
            added = SimpleUploadedFile(
                "calculation.xlsx",
                b"third-file",
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
            response = views.reward_application_actions(self.multipart_request(
                f"/api/reward/applications/{application.pk}/actions",
                {
                    "action": "resubmit_materials",
                    "expectedWorkflowState": application.workflow_state,
                    "expectedUpdatedAt": application.updated_at.isoformat(),
                    "title": "补充附件后的奖励申请",
                    "categoryId": None,
                    "urgency": "normal",
                    "rewardContentHtml": "<p>现场奖励内容</p>",
                    "applicationNoteHtml": "<p>已补充计算表</p>",
                    "retainedAttachmentIds": [first_attachment.pk],
                },
                attachments=[added],
            ), application.pk)
            self.assertEqual(response.status_code, 200, self.data(response))
            application.refresh_from_db()
            revision_two = application.material_revisions.get(version=2)
            self.assertCountEqual(
                revision_one.attachments.values_list("original_name", flat=True),
                ["acceptance.pdf", "details.docx"],
            )
            self.assertCountEqual(
                revision_two.attachments.values_list("original_name", flat=True),
                ["acceptance.pdf", "calculation.xlsx"],
            )
            self.assertCountEqual(
                [row["originalName"] for row in self.data(response)["item"]["attachments"]],
                ["acceptance.pdf", "calculation.xlsx"],
            )
            self.assertTrue(all(Path(row.file.path).exists() for row in application.attachments.all()))

    def test_attachment_validation_enforces_format_count_video_and_total_size(self):
        unsupported = SimpleUploadedFile("archive.zip", b"zip", content_type="application/zip")
        validated, failure = views._validate_material_attachment_set([unsupported])
        self.assertIsNone(validated)
        self.assertEqual(self.data(failure)["code"], "ATTACHMENT_TYPE_NOT_ALLOWED")

        spoofed = SimpleUploadedFile("spoofed.pdf", b"binary", content_type="application/x-msdownload")
        _validated, failure = views._validate_material_attachment_set([spoofed])
        self.assertEqual(self.data(failure)["code"], "ATTACHMENT_TYPE_NOT_ALLOWED")

        empty = SimpleUploadedFile("empty.pdf", b"", content_type="application/pdf")
        _validated, failure = views._validate_material_attachment_set([empty])
        self.assertEqual(self.data(failure)["code"], "ATTACHMENT_EMPTY")

        files = [SimpleUploadedFile(f"file-{index}.pdf", b"x", content_type="application/pdf") for index in range(11)]
        _validated, failure = views._validate_material_attachment_set(files)
        self.assertEqual(self.data(failure)["code"], "ATTACHMENT_COUNT_EXCEEDED")

        videos = [
            SimpleUploadedFile("first.mp4", b"video", content_type="video/mp4"),
            SimpleUploadedFile("second.webm", b"video", content_type="video/webm"),
        ]
        _validated, failure = views._validate_material_attachment_set(videos)
        self.assertEqual(self.data(failure)["code"], "VIDEO_ATTACHMENT_LIMIT_EXCEEDED")

        oversized = SimpleUploadedFile("large.pdf", b"x", content_type="application/pdf")
        oversized.size = views.MAX_TOTAL_ATTACHMENT_SIZE + 1
        _validated, failure = views._validate_material_attachment_set([oversized])
        self.assertEqual(self.data(failure)["code"], "ATTACHMENT_TOTAL_SIZE_EXCEEDED")

    def test_archived_attachments_are_readable_but_direct_writes_are_disabled(self):
        with tempfile.TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            uploaded = SimpleUploadedFile("proof.pdf", b"proof", content_type="application/pdf")
            created = views.reward_applications(self.multipart_request(
                "/api/reward/applications",
                self.create_payload(),
                attachments=[uploaded],
            ))
            application = RewardApplication.objects.get(pk=self.data(created)["item"]["id"])
            attachment = application.attachments.get()

            denied = views.reward_attachment_content(
                self.request("get", f"/api/reward/attachments/{attachment.pk}/content", user="other"),
                attachment.pk,
            )
            self.assertEqual(denied.status_code, 403)
            allowed = views.reward_attachment_content(
                self.request("get", f"/api/reward/attachments/{attachment.pk}/content"),
                attachment.pk,
            )
            self.assertEqual(allowed.status_code, 200)
            allowed.close()

            direct_upload = views.reward_application_attachments(self.multipart_request(
                f"/api/reward/applications/{application.pk}/attachments",
                {},
                attachments=[SimpleUploadedFile("extra.pdf", b"extra", content_type="application/pdf")],
            ), application.pk)
            self.assertEqual(direct_upload.status_code, 405)
            direct_delete = views.reward_attachment_item(
                self.request("delete", f"/api/reward/attachments/{attachment.pk}"),
                attachment.pk,
            )
            self.assertEqual(direct_delete.status_code, 405)
            self.assertTrue(RewardAttachment.objects.filter(pk=attachment.pk).exists())

    def test_material_attachment_migration_links_existing_video_to_latest_revision(self):
        application = self.create_application()
        attachment = RewardAttachment.objects.create(
            application=application,
            attachment_type=RewardAttachment.ATTACHMENT_TYPE_VIDEO,
            file="reward_attachments/existing.mp4",
            original_name="existing.mp4",
            mime_type="video/mp4",
            size=10,
        )
        revision = application.material_revisions.get()
        revision.attachments.clear()
        migration = importlib.import_module("reward_api.migrations.0003_material_attachments")
        migration.link_existing_attachments_to_current_revision(django_apps, None)
        self.assertEqual(revision.attachments.get(), attachment)

    def test_admin_delete_restore_and_purge(self):
        application = self.create_application()
        response = views.reward_application(self.request("delete", f"/api/reward/applications/{application.pk}", user="admin"), application.pk)
        self.assertEqual(response.status_code, 200)
        response = views.restore_reward_application(self.request("post", f"/api/reward/applications/{application.pk}/restore", user="admin"), application.pk)
        self.assertEqual(response.status_code, 200)
        views.reward_application(self.request("delete", f"/api/reward/applications/{application.pk}", user="admin"), application.pk)
        response = views.purge_reward_application(self.request("delete", f"/api/reward/applications/{application.pk}/purge", user="admin"), application.pk)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(RewardApplication.objects.filter(pk=application.pk).exists())

    def test_permanent_delete_removes_versioned_attachment_files(self):
        with tempfile.TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            uploaded = SimpleUploadedFile("proof.pdf", b"proof", content_type="application/pdf")
            created = views.reward_applications(self.multipart_request(
                "/api/reward/applications",
                self.create_payload(),
                attachments=[uploaded],
            ))
            application = RewardApplication.objects.get(pk=self.data(created)["item"]["id"])
            attachment_path = Path(application.attachments.get().file.path)
            self.assertTrue(attachment_path.exists())
            views.reward_application(
                self.request("delete", f"/api/reward/applications/{application.pk}", user="admin"),
                application.pk,
            )
            purged = views.purge_reward_application(
                self.request("delete", f"/api/reward/applications/{application.pk}/purge", user="admin"),
                application.pk,
            )
            self.assertEqual(purged.status_code, 200)
            self.assertFalse(attachment_path.exists())


class RewardContentMigrationTests(TransactionTestCase):
    migrate_from = ("reward_api", "0003_material_attachments")
    migrate_to = ("reward_api", "0004_reward_content_and_application_notes")

    def setUp(self):
        super().setUp()
        executor = MigrationExecutor(connection)
        executor.migrate([self.migrate_from])
        legacy_apps = executor.loader.project_state([self.migrate_from]).apps
        LegacyApplication = legacy_apps.get_model("reward_api", "RewardApplication")
        LegacyAttachment = legacy_apps.get_model("reward_api", "RewardAttachment")
        LegacyRevision = legacy_apps.get_model("reward_api", "RewardMaterialRevision")
        application = LegacyApplication.objects.create(
            title="旧版奖励申请",
            urgency="normal",
            reward_description_html="<p>旧版申请说明</p>",
            reward_description_text="旧版申请说明",
            creator_user_id="creator",
            creator_name="申请人",
            recipient_user_id="recipient",
            recipient_name="奖励对象",
            executor_user_id="executor",
            executor_name="执行人甲",
        )
        attachment = LegacyAttachment.objects.create(
            application=application,
            attachment_type="file",
            file="reward_attachments/legacy-proof.pdf",
            original_name="legacy-proof.pdf",
            mime_type="application/pdf",
            size=12,
        )
        revision = LegacyRevision.objects.create(
            application=application,
            version=1,
            title=application.title,
            category_id_snapshot=None,
            category_name="",
            urgency="normal",
            reward_description_html="<p>旧版申请说明</p>",
            reward_description_text="旧版申请说明",
            submitted_by_user_id="creator",
            submitted_by_name="申请人",
        )
        revision.attachments.add(attachment)
        self.application_id = application.pk
        self.attachment_id = attachment.pk

        MigrationExecutor(connection).migrate([self.migrate_to])

    def tearDown(self):
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())
        super().tearDown()

    def test_legacy_description_becomes_application_note_and_attachments_are_retained(self):
        application = RewardApplication.objects.get(pk=self.application_id)
        revision = RewardMaterialRevision.objects.get(application_id=self.application_id, version=1)
        self.assertEqual(application.application_note_text, "旧版申请说明")
        self.assertEqual(application.reward_content_text, "")
        self.assertEqual(revision.application_note_text, "旧版申请说明")
        self.assertEqual(revision.reward_content_text, "")
        self.assertEqual(revision.attachments.get().pk, self.attachment_id)
