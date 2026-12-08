from datetime import timedelta
from html import escape
import json
from pathlib import Path
import tempfile
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from unittest.mock import Mock, patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import close_old_connections, connection, transaction
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from platform_auth.robot_messages import RobotMessageError

from . import notifications, tests as fixtures, views
from .models import FeedbackCategory, FeedbackFollow, FeedbackItem, FeedbackNotification


class NotificationWorkflowTests(TestCase):
    employees = fixtures.FeedbackItemTests.employees
    setUp = fixtures.FeedbackItemTests.setUp
    request = fixtures.FeedbackItemTests.request
    create_item = fixtures.FeedbackItemTests.create_item
    snapshot = fixtures.FeedbackItemTests.snapshot
    process = fixtures.FeedbackItemTests.process
    payload = staticmethod(fixtures.FeedbackItemTests.payload)

    def followers(self, item, *user_ids):
        for user_id in user_ids or ("other-user",):
            FeedbackFollow.objects.get_or_create(item=item, user_id=user_id)

    def assert_card(self, row, title, second_line, task_title="需要改进的流程"):
        heading = f"【我要提议】{title}"
        self.assertEqual(row.message["title"], heading)
        self.assertEqual(row.message["contentHtml"],
                         f"<h3>{escape(heading)}</h3><p>标题：{escape(task_title)}</p><p>{escape(second_line)}</p>")
        self.assertEqual(len(row.message["buttons"]), 1)
        self.assertEqual(row.message["buttons"][0]["title"], "查看详情")

    def step(self, item, action, actor, expected, **kwargs):
        before = FeedbackNotification.objects.count()
        response = self.process(item, action, user_id=actor, user_name=actor, **kwargs)
        self.assertEqual(response.status_code, 201, self.payload(response))
        record = self.payload(response)["record"]
        rows = FeedbackNotification.objects.filter(event_key=f"process:{record['id']}")
        self.assertSetEqual(set(rows.values_list("user_id", flat=True)), set(expected))
        self.assertEqual(FeedbackNotification.objects.count() - before, len(expected))
        item.refresh_from_db()
        return rows

    def test_create_card_uses_task_title_operation_and_portal_drawer_button(self):
        category = FeedbackCategory.objects.create(name="通知测试")
        request = self.request("post", "/api/feedback/items", {
            "title": "坐垫问题", "detailHtml": "<p>需要处理</p>", "assigneeUserId": "owner-1",
            "categoryId": category.pk, "orgRevision": "7",
        })
        with patch.object(views, "get_auth_organization_snapshot", return_value=self.snapshot()), \
             patch.object(notifications, "RobotMessageClient") as client:
            response = views.feedback_items(request)
        self.assertEqual(response.status_code, 201, self.payload(response))
        row = FeedbackNotification.objects.get()
        self.assertEqual(row.user_id, "owner-1")
        self.assertEqual(row.status, "pending")
        self.assertEqual(row.message["type"], "actionCard")
        self.assert_card(row, "你有一条新的任务", "发起人：创建人甲", task_title="坐垫问题")
        self.assertEqual(row.message["buttons"], [{
            "title": "查看详情", "url": f"https://oa.hzmaijie.com:4433/?app=feedback&itemId={row.item_id}",
        }])
        client.assert_not_called()

    def test_transfer_complete_return_and_confirm_notify_correct_people_once(self):
        item = self.create_item()
        self.followers(item, "other-user", "creator-1")
        rows = self.step(item, "accepted", "owner-1", {"creator-1", "other-user"}, content="")
        self.assert_card(rows.get(user_id="creator-1"), "你发起的任务已接受", "接收人：owner-1")
        self.assert_card(rows.get(user_id="other-user"), "你关注的任务有新动态", "操作：owner-1 · 接受任务")
        with patch.object(views, "get_auth_organization_snapshot", return_value=self.snapshot()):
            rows = self.step(item, "transferred", "owner-1", {"owner-2"},
                      assignee_user_id="owner-2", expected_assignee_user_id="owner-1",
                      org_revision="7", follow_after_transfer=True)
        self.assert_card(rows.get(user_id="owner-2"), "你有一条转交的任务", "转交人：owner-1")
        rows = self.step(item, "progress", "owner-2", {"owner-2", "creator-1", "other-user", "owner-1"})
        self.assert_card(rows.get(user_id="creator-1"), "你的任务有新动态", "操作：owner-2 · 登记处理")
        rows = self.step(item, "completed", "owner-2", {"creator-1", "other-user", "owner-1"})
        self.assert_card(rows.get(user_id="creator-1"), "你有一条任务待确认完成", "提交人：owner-2")
        rows = self.step(item, "returned", "creator-1", {"owner-2", "creator-1", "other-user", "owner-1"})
        self.assert_card(rows.get(user_id="owner-2"), "你的任务被退回处理", "退回人：creator-1")
        self.step(item, "completed", "owner-2", {"creator-1", "other-user", "owner-1"})
        self.step(item, "archived", "creator-1", set())
        self.assertEqual(item.workflow_stage, FeedbackItem.WORKFLOW_STAGE_ARCHIVED)

    def test_admin_transfer_only_notifies_new_assignee_and_names_actual_actor(self):
        item = self.create_item(workflow_stage="processing")
        self.followers(item, "creator-1", "owner-1", "other-user")
        with patch.object(views, "get_auth_organization_snapshot", return_value=self.snapshot()):
            self.step(item, "transferred", "creator-2", {"owner-2"},
                      assignee_user_id="owner-2", expected_assignee_user_id="owner-1",
                      org_revision="7", system_admin=True)
        self.assert_card(FeedbackNotification.objects.get(user_id="owner-2"),
                         "你有一条转交的任务", "转交人：creator-2")

    def test_new_assignee_who_is_creator_and_follower_receives_one_assignment_card(self):
        item = self.create_item(creator_user_id="owner-2", creator_name="负责人乙")
        self.followers(item, "owner-2")
        with patch.object(views, "get_auth_organization_snapshot", return_value=self.snapshot()):
            self.step(item, "transferred", "owner-1", {"owner-2"},
                      assignee_user_id="owner-2", expected_assignee_user_id="owner-1", org_revision="7")
        self.assert_card(FeedbackNotification.objects.get(), "你有一条转交的任务", "转交人：owner-1")

    def test_abort_request_rejection_approval_and_direct_termination(self):
        item = self.create_item(workflow_stage="processing")
        self.followers(item)
        rows = self.step(item, "abort_requested", "owner-1", {"creator-1", "other-user"})
        self.assert_card(rows.get(user_id="creator-1"), "你有一条放弃申请待确认", "申请人：owner-1")
        rows = self.step(item, "abort_rejected", "creator-1", {"owner-1", "other-user"},
                  expected_abort_request_id=item.pending_abort_record_id)
        self.assert_card(rows.get(user_id="owner-1"), "你的放弃申请未通过", "确认人：creator-1")
        self.step(item, "abort_requested", "owner-1", {"creator-1", "other-user"})
        self.step(item, "abort_approved", "creator-1", set(),
                  expected_abort_request_id=item.pending_abort_record_id)
        self.assertEqual(item.workflow_stage, FeedbackItem.WORKFLOW_STAGE_ABORTED)
        another = self.create_item()
        self.followers(another)
        rows = self.step(another, "aborted_by_creator", "creator-1", {"owner-1", "other-user"})
        self.assert_card(rows.get(user_id="owner-1"), "你的任务已终止", "操作人：creator-1")

    def test_unfollow_stops_future_updates_but_role_notifications_remain(self):
        item = self.create_item(workflow_stage="processing")
        self.followers(item, "other-user", "creator-1")
        for user_id in ("other-user", "creator-1"):
            views.feedback_item_follow(self.request("delete", "/", user_id=user_id), item.pk)
        self.assertEqual(FeedbackNotification.objects.count(), 0)
        self.step(item, "completed", "owner-1", {"creator-1"})

    def test_invalid_stale_and_unauthorized_operations_do_not_enqueue(self):
        item = self.create_item()
        for action, actor, kwargs in (
            ("accepted", "other-user", {}),
            ("progress", "owner-1", {"content": ""}),
            ("completed", "owner-1", {"expected_stage": "processing"}),
        ):
            response = self.process(item, action, user_id=actor, user_name=actor, **kwargs)
            self.assertGreaterEqual(response.status_code, 400)
        self.assertFalse(FeedbackNotification.objects.exists())

    def test_edit_noop_delete_restore_and_purge(self):
        category = FeedbackCategory.objects.create(name="测试")
        new_category = FeedbackCategory.objects.create(name="新的分类")
        item = self.create_item(category=category)
        self.followers(item, "creator-1", "owner-1", "other-user")
        payload = {
            "title": "新的标题", "detailHtml": "<p>修改后的内容</p>",
            "categoryId": new_category.pk, "expectedCompletionDate": "2026-12-01", "orgRevision": "7",
        }
        with patch.object(views, "get_auth_organization_snapshot", return_value=self.snapshot()):
            for _ in range(2):
                response = views.feedback_item(self.request("patch", "/", payload), item.pk)
                self.assertEqual(response.status_code, 200, self.payload(response))
        item.refresh_from_db()
        self.assertEqual(item.title, payload["title"])
        self.assertEqual(item.detail_text, "修改后的内容")
        self.assertEqual(item.category_id, new_category.pk)
        self.assertEqual(item.expected_completion_date.isoformat(), "2026-12-01")
        self.assertEqual(item.history_entries.filter(action="update").count(), 1)
        self.assertFalse(FeedbackNotification.objects.exists())
        for _ in range(2):
            self.assertEqual(views.feedback_item(self.request("delete", "/"), item.pk).status_code, 200)
        item.refresh_from_db()
        self.assertIsNotNone(item.deleted_at)
        self.assertEqual(item.history_entries.filter(action="delete").count(), 1)
        self.assertFalse(FeedbackNotification.objects.exists())
        for _ in range(2):
            self.assertEqual(views.restore_feedback_item(self.request("post", "/"), item.pk).status_code, 200)
        item.refresh_from_db()
        self.assertIsNone(item.deleted_at)
        self.assertEqual(item.history_entries.filter(action="restore").count(), 1)
        self.assertFalse(FeedbackNotification.objects.exists())
        views.feedback_item(self.request("delete", "/"), item.pk)
        response = views.purge_feedback_item(self.request("delete", "/", system_admin=True), item.pk)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(FeedbackItem.objects.filter(pk=item.pk).exists())
        self.assertFalse(FeedbackNotification.objects.exists())

    def test_attachment_upload_replace_delete_and_retry(self):
        item = self.create_item()
        self.followers(item)
        with tempfile.TemporaryDirectory() as directory, override_settings(MEDIA_ROOT=Path(directory)):
            for _ in range(2):
                request = self.factory.post("/", {
                    "attachmentType": "video",
                    "file": SimpleUploadedFile("clip.mp4", b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64, content_type="video/mp4"),
                })
                request.auth_user_id, request.auth_user_name = "creator-1", "创建人甲"
                response = views.feedback_item_attachments(request, item.pk)
                self.assertEqual(response.status_code, 201, self.payload(response))
            attachment_id = self.payload(response)["item"]["id"]
            for _ in range(2):
                response = views.feedback_attachment_item(self.request("delete", "/"), attachment_id)
                self.assertEqual(response.status_code, 200)
        for action in ("attachment_added", "attachment_replaced", "attachment_deleted"):
            self.assertEqual(FeedbackNotification.objects.filter(action=action).count(), 3)

    def test_transaction_rollback_discards_notifications_and_business_changes(self):
        item = self.create_item()
        with self.assertRaises(RuntimeError):
            with transaction.atomic():
                self.step(item, "accepted", "owner-1", {"creator-1"}, content="")
                raise RuntimeError("later transaction failure")
        self.assertFalse(FeedbackNotification.objects.exists())
        item.refresh_from_db()
        self.assertEqual(item.workflow_stage, "review")

    def test_many_followers_deduplicate_and_preserve_immutable_snapshot(self):
        item = self.create_item(title="A <script> & C")
        self.followers(item, "owner-1", "creator-1", *[f"watch-{i}" for i in range(105)])
        notifications.enqueue_notification(item, event_key="test:1", action="progress", actor_name="<操作人>")
        rows = FeedbackNotification.objects.all()
        self.assertEqual(rows.count(), 107)
        saved = rows.first().message
        item.title = "改过的标题"
        notifications.enqueue_notification(item, event_key="test:1", action="progress", actor_name="别人")
        self.assertEqual(rows.count(), 107)
        self.assertEqual(rows.first().message, saved)
        self.assertIn("&lt;script&gt;", saved["contentHtml"])
        self.assertNotIn("<script>", saved["contentHtml"])


class NotificationDispatchTests(TestCase):
    def setUp(self):
        self.row = FeedbackNotification.objects.create(
            event_key="process:123", item_id=42, action="created", user_id="00123",
            message={"type": "actionCard", "title": "任务", "text": "已发起任务", "buttons": [
                {"title": "查看详情", "url": "https://oa.hzmaijie.com:4433/?app=feedback&itemId=42"},
            ]},
        )
        self.client = Mock()

    def due(self):
        FeedbackNotification.objects.filter(pk=self.row.pk).update(next_attempt_at=timezone.now() - timedelta(seconds=1))

    def test_delivery_sends_card_to_person_then_polls_without_resending(self):
        self.client.send.return_value = {"ok": True, "status": "sending", "id": 9}
        notifications.dispatch_one(self.client)
        self.client.send.assert_called_once_with(
            message_request_id=str(self.row.message_request_id), message=self.row.message,
            user_ids=["00123"], business_key="feedback:42:process:123",
        )
        self.row.refresh_from_db()
        self.assertEqual(self.row.status, "sending")
        self.client.get.return_value = {"ok": True, "status": "accepted", "id": 9}
        self.due()
        notifications.dispatch_one(self.client)
        self.assertEqual(self.client.send.call_count, 1)
        self.row.refresh_from_db()
        self.assertEqual(self.row.status, "accepted")

        self.assertFalse(notifications.dispatch_one(self.client))

    def test_uncertain_send_queries_before_retrying_identical_request(self):
        self.client.send.side_effect = RobotMessageError("超时", code="TIMEOUT", uncertain=True)
        notifications.dispatch_one(self.client)
        original = self.client.send.call_args
        self.due()
        self.client.get.side_effect = RobotMessageError("不存在", code="NOT_FOUND", status_code=404)
        self.client.send.side_effect = None
        self.client.send.return_value = {"ok": True, "status": "sending"}
        notifications.dispatch_one(self.client)
        self.client.get.assert_called_once_with(str(self.row.message_request_id))
        self.assertEqual(self.client.send.call_args, original)

    def test_query_outage_does_not_resubmit_and_unknown_is_terminal(self):
        self.client.send.return_value = {"status": "sending"}
        notifications.dispatch_one(self.client)
        self.due()
        self.client.get.side_effect = RobotMessageError("不可用", code="TIMEOUT", uncertain=True)
        notifications.dispatch_one(self.client)
        self.assertEqual(self.client.send.call_count, 1)
        self.due()
        self.client.get.side_effect = None
        self.client.get.return_value = {"status": "unknown"}
        notifications.dispatch_one(self.client)
        self.row.refresh_from_db()
        self.assertEqual(self.row.status, "unknown")
        self.due()
        self.assertFalse(notifications.dispatch_one(self.client))

    def test_invalid_recipient_does_not_block_other_recipients(self):
        other = FeedbackNotification.objects.create(event_key="process:123", item_id=42, action="created", user_id="00234", message=self.row.message)
        self.client.send.side_effect = [
            RobotMessageError("员工已失效", code="INVALID_REQUEST", status_code=400),
            {"status": "accepted"},
        ]
        notifications.dispatch_one(self.client)
        notifications.dispatch_one(self.client)
        self.row.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual(self.row.status, "failed")
        self.assertEqual(other.status, "accepted")

    def test_active_lease_blocks_duplicate_claim_and_expired_lease_reconciles(self):
        row = notifications._claim()
        self.assertIsNotNone(row)
        self.assertFalse(notifications.dispatch_one(self.client))
        FeedbackNotification.objects.filter(pk=row.pk).update(lease_until=timezone.now() - timedelta(seconds=1))
        self.client.get.return_value = {"status": "accepted"}
        notifications.dispatch_one(self.client)
        self.client.send.assert_not_called()
        self.row.refresh_from_db()
        self.assertEqual(self.row.status, "accepted")


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL transaction isolation")
class NotificationConcurrencyTests(TransactionTestCase):
    def test_two_dispatchers_cannot_claim_the_same_delivery(self):
        row = FeedbackNotification.objects.create(event_key="concurrent", item_id=42, action="created", user_id="00123", message={})
        barrier = Barrier(2)

        def claim():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                claimed = notifications._claim()
                return claimed.pk if claimed else None
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(claim) for _ in range(2)]
            results = [future.result(timeout=15) for future in futures]
        self.assertEqual(results.count(row.pk), 1)
        self.assertEqual(results.count(None), 1)

    def test_uncommitted_business_transaction_is_invisible_to_dispatcher(self):
        def count():
            close_old_connections()
            try:
                return FeedbackNotification.objects.count()
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                item = FeedbackItem.objects.create(title="事务测试", assignee_user_id="00123", creator_user_id="00456")
                notifications.enqueue_notification(item, event_key="uncommitted", action="created", actor_name="发起人")
                self.assertEqual(pool.submit(count).result(timeout=10), 0)
            self.assertEqual(pool.submit(count).result(timeout=10), 1)
