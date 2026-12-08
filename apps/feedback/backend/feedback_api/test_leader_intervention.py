"""Leader intervention is a separate, permission-checked round of task handling."""
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from . import tests as fixtures, views
from .daily_summary import personal_task_counts
from .models import FeedbackFollow, FeedbackItem, FeedbackNotification, FeedbackProcessRecord
from .statistics import _with_completion


class LeaderInterventionTests(TestCase):
    employees = [*fixtures.FeedbackItemTests.employees, {"userId": "creator-1", "name": "创建人甲", "status": "在职", "accountStatus": "启用"}]
    setUp = fixtures.FeedbackItemTests.setUp
    request = fixtures.FeedbackItemTests.request
    create_item = fixtures.FeedbackItemTests.create_item
    snapshot = fixtures.FeedbackItemTests.snapshot
    process = fixtures.FeedbackItemTests.process
    payload = staticmethod(fixtures.FeedbackItemTests.payload)

    def act(self, item, action, actor="creator-1", **changes):
        data = {
            "action": action, "contentHtml": "<p><strong>介入说明与评价</strong></p>",
            "expectedWorkflowStage": item.workflow_stage,
            "expectedAssigneeUserId": item.assignee_user_id,
            "expectedAbortRequestId": item.pending_abort_record_id,
            "expectedInterventionRequestId": item.intervention_request_id,
            "interventionUserId": "owner-2", "orgRevision": "7",
            **changes,
        }
        with patch.object(views, "get_auth_organization_snapshot", return_value=self.snapshot()):
            response = views.feedback_item_process_records(self.request(
                "post", f"/api/feedback/items/{item.pk}/process-records", data,
                user_id=actor, user_name=actor,
            ), item.pk)
        return response

    def start(self, item, actor="creator-1"):
        response = self.act(item, "intervention_requested", actor)
        self.assertEqual(response.status_code, 201, self.payload(response))
        item.refresh_from_db()
        return self.payload(response)

    def test_all_nonterminal_source_stages_and_both_requesters(self):
        for stage in ("review", "processing", "completed", "pending_abort"):
            for actor in ("creator-1", "owner-1"):
                with self.subTest(stage=stage, actor=actor):
                    item = self.create_item(workflow_stage="processing" if stage == "pending_abort" else stage)
                    if stage == "pending_abort":
                        response = self.process(item, "abort_requested", user_id="owner-1", user_name="负责人")
                        self.assertEqual(response.status_code, 201)
                        item.refresh_from_db()
                    data = self.start(item, actor)
                    self.assertEqual(data["item"]["workflowState"], "leader_intervention")
                    self.assertEqual(item.assignee_user_id, "owner-1")
                    self.assertEqual(item.intervention_user_id, "owner-2")
                    self.assertIsNone(item.pending_abort_record_id)
                    self.assertEqual(data["record"]["targetName"], "负责人乙")
                    self.assertEqual(item.intervention_request.actor_user_id, actor)

    def test_terminal_deleted_and_unauthorized_requesters_cannot_start(self):
        for values, actor in (({"workflow_stage": "archived"}, "creator-1"),
                              ({"workflow_stage": "aborted"}, "owner-1"),
                              ({"workflow_status": "aborted"}, "creator-1"),
                              ({"deleted_at": timezone.now()}, "creator-1"),
                              ({}, "other-user")):
            item = self.create_item(**values)
            response = self.act(item, "intervention_requested", actor)
            self.assertIn(response.status_code, (403, 409))
            self.assertFalse(item.process_records.exists())

    def test_only_target_decides_and_normal_actions_are_paused(self):
        item = self.create_item(workflow_stage="processing")
        self.start(item)
        for actor in ("creator-1", "owner-1", "other-user"):
            response = self.act(item, "intervention_continued", actor)
            self.assertIn(response.status_code, (403, 409))
            self.assertEqual(views._available_process_actions(item, actor), [])
        for action in ("completed", "transferred", "aborted_by_creator", "progress", "intervention_requested"):
            if action == "transferred":
                with patch.object(views, "get_auth_organization_snapshot", return_value=self.snapshot()):
                    response = self.process(item, action, user_id="owner-1", user_name="负责人", assignee_user_id="owner-2", expected_assignee_user_id="owner-1", org_revision="7")
            else:
                response = self.act(item, action, "creator-1")
            self.assertIn(response.status_code, (403, 409))
        self.assertEqual(views._available_process_actions(item, "owner-2"), ["intervention_continued", "intervention_abandoned"])
        self.assertEqual(views._available_process_actions(item, "creator-1", can_manage_app=True), [])

    def test_continue_returns_original_assignee_and_allows_repeated_rounds(self):
        item = self.create_item(workflow_stage="completed")
        self.start(item)
        first_round = item.intervention_request_id
        response = self.act(item, "intervention_continued", "owner-2")
        self.assertEqual(response.status_code, 201, self.payload(response))
        item.refresh_from_db()
        self.assertEqual(item.workflow_stage, "processing")
        self.assertEqual(item.assignee_user_id, "owner-1")
        self.assertEqual(item.intervention_user_id, "")
        self.assertIsNone(item.intervention_request_id)
        self.start(item, "owner-1")
        response = self.act(item, "intervention_abandoned", "owner-2", expectedInterventionRequestId=first_round)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.payload(response)["code"], "INTERVENTION_REQUEST_CHANGED")
        self.assertEqual(item.process_records.count(), 3)

    def test_support_abandon_enters_ordinary_creator_confirmation(self):
        for decision, expected_stage in (("abort_approved", "aborted"), ("abort_rejected", "processing")):
            item = self.create_item()
            self.start(item)
            response = self.act(item, "intervention_abandoned", "owner-2")
            self.assertEqual(response.status_code, 201, self.payload(response))
            item.refresh_from_db()
            self.assertEqual(self.payload(response)["item"]["workflowState"], "pending_abort")
            self.assertEqual(item.pending_abort_record.action, "intervention_abandoned")
            self.assertEqual(item.pending_abort_from_stage, "processing")
            self.assertIsNone(item.intervention_request_id)
            response = self.process(item, decision, user_id="creator-1", user_name="发起人", expected_abort_request_id=item.pending_abort_record_id)
            self.assertEqual(response.status_code, 201, self.payload(response))
            item.refresh_from_db()
            self.assertEqual(item.workflow_stage, expected_stage)

    def test_personnel_revision_state_validation_and_rich_text_sanitizing(self):
        item = self.create_item()
        for payload, status in (({"interventionUserId": ""}, 400), ({"interventionUserId": "missing"}, 400),
                                ({"orgRevision": "6"}, 409), ({"expectedAssigneeUserId": "old"}, 409),
                                ({"expectedAbortRequestId": 99}, 409), ({"contentHtml": "<p><br></p>"}, 400)):
            response = self.act(item, "intervention_requested", **payload)
            self.assertEqual(response.status_code, status, self.payload(response))
            self.assertFalse(item.process_records.exists())
        data = self.payload(self.act(item, "intervention_requested", contentHtml='<p><strong>有效说明</strong><script>alert(1)</script><img src="javascript:x" onerror="x"></p>'))
        self.assertIn("<strong>有效说明</strong>", data["record"]["contentHtml"])
        self.assertNotIn("<script", data["record"]["contentHtml"])
        self.assertNotIn("javascript:", data["record"]["contentHtml"])
        item.refresh_from_db()
        for content in ("", "<p><br></p>"):
            self.assertEqual(self.act(item, "intervention_continued", "owner-2", contentHtml=content).status_code, 400)

    def test_target_can_be_creator_or_current_assignee_without_leader_role(self):
        for target in ("creator-1", "owner-1"):
            item = self.create_item()
            response = self.act(item, "intervention_requested", interventionUserId=target)
            self.assertEqual(response.status_code, 201, self.payload(response))
            item.refresh_from_db()
            self.assertEqual(self.act(item, "intervention_continued", target).status_code, 201)

    def test_task_scopes_counts_daily_summary_and_completion_invalidation(self):
        item = self.create_item(workflow_stage="completed")
        FeedbackProcessRecord.objects.create(item=item, action="completed", from_stage="processing", to_stage="completed", actor_user_id="owner-1", actor_name="负责人")
        self.assertTrue(_with_completion(FeedbackItem.objects.filter(pk=item.pk)).exists())
        self.start(item)
        self.assertFalse(_with_completion(FeedbackItem.objects.filter(pk=item.pk)).exists())
        self.assertEqual(personal_task_counts(), {"owner-2": {"pendingAcceptance": 0, "pendingConfirmation": 1, "inProgress": 0}})
        summary = self.payload(views.feedback_task_summary(self.request("get", "/api/feedback/task-summary", user_id="owner-2")))
        self.assertEqual(summary["awaitingConfirmationCount"], 1)
        for scope in ("all", "assigned", "participating"):
            response = views.feedback_items(self.request("get", "/api/feedback/items", user_id="owner-2", params={"scope": scope, "needsConfirmation": "1" if scope == "all" else "0", "workflowState": "leader_intervention"}))
            self.assertEqual(response.status_code, 200, self.payload(response))
            self.assertEqual(self.payload(response)["items"][0]["id"], item.pk)
            self.assertEqual(self.payload(response)["workflowCounts"]["leader_intervention"], 1)

    def test_notification_recipients_cards_followers_and_silent_confirmation(self):
        item = self.create_item()
        FeedbackFollow.objects.create(item=item, user_id="other-user")
        self.start(item)
        rows = FeedbackNotification.objects.filter(action="intervention_requested")
        self.assertSetEqual(set(rows.values_list("user_id", flat=True)), {"owner-2", "other-user"})
        card = rows.get(user_id="owner-2").message
        self.assertEqual(card["title"], "【我要提议】你有一条任务待介入")
        self.assertIn("<p>标题：需要改进的流程</p><p>申请人：creator-1</p>", card["contentHtml"])
        self.assertTrue(card["buttons"][0]["url"].endswith(f"?app=feedback&itemId={item.pk}"))
        self.assertEqual(self.act(item, "intervention_continued", "owner-2").status_code, 201)
        self.assertSetEqual(set(FeedbackNotification.objects.filter(action="intervention_continued").values_list("user_id", flat=True)), {"owner-1", "other-user"})
        item.refresh_from_db()
        self.start(item)
        self.assertEqual(self.act(item, "intervention_abandoned", "owner-2").status_code, 201)
        self.assertSetEqual(set(FeedbackNotification.objects.filter(action="intervention_abandoned").values_list("user_id", flat=True)), {"creator-1", "other-user"})
        item.refresh_from_db()
        self.assertEqual(self.process(item, "abort_approved", user_id="creator-1", user_name="发起人", expected_abort_request_id=item.pending_abort_record_id).status_code, 201)
        self.assertFalse(FeedbackNotification.objects.filter(action="abort_approved").exists())


from concurrent.futures import ThreadPoolExecutor
import json
from threading import Barrier
from unittest import skipUnless
from django.db import close_old_connections, connection
from django.test import RequestFactory, TransactionTestCase
from .models import AppPermissionRule


@skipUnless(connection.vendor == "postgresql", "Intervention concurrency requires PostgreSQL")
class LeaderInterventionConcurrencyTests(TransactionTestCase):
    def test_simultaneous_decisions_save_only_one_evaluation_and_notification(self):
        AppPermissionRule.objects.create(permission="user", scope_type="employee", target_id="leader", target_name="介入人")
        item = FeedbackItem.objects.create(title="并发介入", detail_html="<p>说明</p>", assignee_user_id="owner", assignee_name="负责人", creator_user_id="creator", creator_name="发起人", workflow_stage="leader_intervention", intervention_user_id="leader", intervention_name="介入人")
        request_record = FeedbackProcessRecord.objects.create(item=item, action="intervention_requested", from_stage="processing", to_stage="leader_intervention", actor_user_id="creator", target_user_id="leader")
        item.intervention_request = request_record
        item.save()
        barrier = Barrier(2)
        def decide(action):
            close_old_connections()
            try:
                request = RequestFactory().post(f"/api/feedback/items/{item.pk}/process-records", data=json.dumps({"action": action, "contentHtml": "<p>评价</p>", "expectedWorkflowStage": "leader_intervention", "expectedInterventionRequestId": request_record.pk}), content_type="application/json")
                request.auth_user_id = request.auth_user_name = request.auth_actor_user_id = request.auth_actor_name = "leader"
                request.auth_is_proxy = request.auth_can_use_system_admin = False
                barrier.wait(timeout=10)
                return views.feedback_item_process_records(request, item.pk).status_code
            finally:
                close_old_connections()
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(decide, action) for action in ("intervention_continued", "intervention_abandoned")]
            self.assertEqual(sorted(f.result(timeout=20) for f in futures), [201, 409])
        self.assertEqual(item.process_records.exclude(action="intervention_requested").count(), 1)
        self.assertEqual(FeedbackNotification.objects.count(), 1)
