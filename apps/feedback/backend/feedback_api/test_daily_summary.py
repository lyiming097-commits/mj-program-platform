from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone as dt_timezone
from io import StringIO
from threading import Barrier
from unittest import skipUnless
from unittest.mock import Mock, patch

from django.core.management import call_command
from django.db import close_old_connections, connection
from django.test import TestCase, TransactionTestCase, override_settings

from . import daily_summary, notifications
from .models import (
    FeedbackDailySummarySchedule, FeedbackFollow, FeedbackItem,
    FeedbackNotification, FeedbackProcessRecord,
)

DUE = datetime(2026, 10, 21, 1, 0, tzinfo=dt_timezone.utc)  # Beijing 09:00


def task(**overrides):
    values = {
        "title": "统计测试", "detail_html": "", "assignee_user_id": "owner",
        "assignee_name": "负责人", "creator_user_id": "creator", "creator_name": "发起人",
    }
    values.update(overrides)
    return FeedbackItem.objects.create(**values)


def pending_abort(item):
    record = FeedbackProcessRecord.objects.create(
        item=item, action="abort_requested", from_stage=item.workflow_stage, to_stage=item.workflow_stage,
    )
    item.pending_abort_record = record
    item.save(update_fields=["pending_abort_record"])
    return item


class DailySummaryTests(TestCase):
    def setUp(self):
        self.schedule, _ = FeedbackDailySummarySchedule.objects.update_or_create(
            pk=1, defaults={"next_run_at": DUE, "last_run_at": None, "last_recipient_count": 0},
        )

    def test_counts_use_current_owner_or_confirmer_and_exclude_finished_tasks(self):
        for _ in range(2):
            task()
        active = task(workflow_stage="processing", executor_users=[{"userId": "executor", "name": "执行人"}])
        FeedbackFollow.objects.create(item=active, user_id="watcher")
        task(workflow_stage="processing")
        task(workflow_stage="completed")
        for stage in ("review", "processing", "completed"):
            pending_abort(task(workflow_stage=stage))
        task(assignee_user_id="same", creator_user_id="same", workflow_stage="completed")
        for stage in ("archived", "aborted"):
            task(workflow_stage=stage)
        pending_abort(task(workflow_stage="archived"))
        task(deleted_at=DUE)
        task(workflow_status="aborted", workflow_stage="processing")
        task(assignee_user_id="")
        self.assertEqual(daily_summary.personal_task_counts(), {
            "owner": {"pendingAcceptance": 2, "pendingConfirmation": 0, "inProgress": 2},
            "creator": {"pendingAcceptance": 0, "pendingConfirmation": 4, "inProgress": 0},
            "same": {"pendingAcceptance": 0, "pendingConfirmation": 1, "inProgress": 0},
        })

    @override_settings(TIME_ZONE="UTC")
    def test_beijing_nine_boundary_and_exact_card_order_with_zero_counts(self):
        task(assignee_user_id="00123")
        self.assertEqual(daily_summary.enqueue_due_daily_summary(now=DUE - timedelta(seconds=1)), 0)
        self.assertFalse(FeedbackNotification.objects.exists())
        self.assertEqual(daily_summary.enqueue_due_daily_summary(now=DUE), 1)
        row = FeedbackNotification.objects.get()
        self.assertEqual(row.user_id, "00123")
        self.assertIsNone(row.item_id)
        self.assertEqual(row.action, "daily_summary")
        self.assertEqual(row.event_key, "daily-summary:2026-10-21")
        self.assertEqual(row.message, {
            "type": "actionCard", "title": "【我要提议】你的每日任务统计",
            "contentHtml": "<h3>【我要提议】你的每日任务统计</h3>"
                           "<p>你有 <strong>1</strong> 条任务待接收</p>"
                           "<p>你有 <strong>0</strong> 条任务待确认</p>"
                           "<p>你有 <strong>0</strong> 条任务进行中</p>",
            "buttons": [{"title": "查看任务", "url": "https://oa.hzmaijie.com:4433/?app=feedback"}],
        })
        self.schedule.refresh_from_db()
        self.assertEqual(self.schedule.next_run_at, DUE + timedelta(days=1))
        self.assertEqual(self.schedule.last_run_at, DUE)
        self.assertEqual(self.schedule.last_recipient_count, 1)

    def test_all_zero_skips_recipients_and_does_not_keep_recounting_that_day(self):
        task(workflow_stage="archived")
        self.assertEqual(daily_summary.enqueue_due_daily_summary(now=DUE), 0)
        self.assertFalse(FeedbackNotification.objects.exists())
        self.schedule.refresh_from_db()
        self.assertEqual(self.schedule.last_recipient_count, 0)
        task()
        with patch.object(daily_summary, "personal_task_counts") as count:
            self.assertEqual(daily_summary.enqueue_due_daily_summary(now=DUE + timedelta(hours=2)), 0)
            count.assert_not_called()
        self.assertEqual(daily_summary.enqueue_due_daily_summary(now=DUE + timedelta(days=1)), 1)

    def test_restart_same_day_preserves_snapshot_and_next_day_gets_new_counts(self):
        task()
        daily_summary.enqueue_due_daily_summary(now=DUE)
        original = FeedbackNotification.objects.get()
        task(workflow_stage="processing")
        self.assertEqual(daily_summary.enqueue_due_daily_summary(now=DUE + timedelta(minutes=1)), 0)
        self.assertEqual(FeedbackNotification.objects.count(), 1)
        self.assertEqual(daily_summary.enqueue_due_daily_summary(now=DUE + timedelta(days=1)), 1)
        original.refresh_from_db()
        newest = FeedbackNotification.objects.exclude(pk=original.pk).get()
        self.assertNotEqual(newest.message_request_id, original.message_request_id)
        self.assertIn("<strong>0</strong> 条任务进行中", original.message["contentHtml"])
        self.assertIn("<strong>1</strong> 条任务进行中", newest.message["contentHtml"])

    def test_missed_days_are_not_replayed_and_nothing_is_sent_before_nine(self):
        task()
        now = DUE + timedelta(days=3, hours=-1)
        self.assertEqual(daily_summary.enqueue_due_daily_summary(now=now), 0)
        self.assertFalse(FeedbackNotification.objects.exists())
        self.schedule.refresh_from_db()
        self.assertEqual(self.schedule.next_run_at, DUE + timedelta(days=3))
        self.assertEqual(daily_summary.enqueue_due_daily_summary(now=now + timedelta(hours=2)), 1)
        self.assertEqual(FeedbackNotification.objects.get().event_key, "daily-summary:2026-10-24")

    def test_late_recovery_only_builds_todays_summary(self):
        task()
        self.assertEqual(daily_summary.enqueue_due_daily_summary(now=DUE + timedelta(days=4, minutes=5)), 1)
        self.assertEqual(FeedbackNotification.objects.get().event_key, "daily-summary:2026-10-25")

    def test_failed_outbox_transaction_is_retryable_without_advancing_schedule(self):
        task()
        with patch.object(FeedbackDailySummarySchedule, "save", side_effect=RuntimeError("write failed")):
            with self.assertRaises(RuntimeError):
                daily_summary.enqueue_due_daily_summary(now=DUE)
        self.assertFalse(FeedbackNotification.objects.exists())
        self.schedule.refresh_from_db()
        self.assertEqual(self.schedule.next_run_at, DUE)
        self.assertEqual(daily_summary.enqueue_due_daily_summary(now=DUE), 1)

    def test_manual_cursor_reset_cannot_change_or_duplicate_existing_cards(self):
        task()
        daily_summary.enqueue_due_daily_summary(now=DUE)
        original = FeedbackNotification.objects.get()
        task()
        FeedbackDailySummarySchedule.objects.filter(pk=1).update(next_run_at=DUE)
        daily_summary.enqueue_due_daily_summary(now=DUE + timedelta(minutes=1))
        current = FeedbackNotification.objects.get()
        self.assertEqual(current.message_request_id, original.message_request_id)
        self.assertEqual(current.message, original.message)

    def test_scheduler_is_invoked_by_dispatch_command_and_uses_daily_business_key(self):
        task()
        client = Mock()
        client.send.return_value = {"status": "accepted"}
        with patch.object(daily_summary.timezone, "now", return_value=DUE), \
             patch.object(notifications, "RobotMessageClient", return_value=client):
            call_command("dispatch_feedback_notifications", once=True, limit=1, stdout=StringIO())
        row = FeedbackNotification.objects.get()
        self.assertEqual(row.status, "accepted")
        self.assertEqual(client.send.call_args.kwargs["business_key"], "feedback:daily-summary:2026-10-21")
        self.assertEqual(client.send.call_args.kwargs["user_ids"], ["owner"])

    def test_initial_schedule_uses_next_beijing_nine_not_immediate_catchup(self):
        self.assertEqual(daily_summary.next_daily_summary_at(DUE - timedelta(seconds=1)), DUE)
        self.assertEqual(daily_summary.next_daily_summary_at(DUE), DUE + timedelta(days=1))
        self.assertEqual(daily_summary.next_daily_summary_at(DUE + timedelta(hours=6)), DUE + timedelta(days=1))


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL row locking")
class DailySummaryConcurrencyTests(TransactionTestCase):
    def test_concurrent_schedulers_create_one_daily_card(self):
        FeedbackDailySummarySchedule.objects.update_or_create(pk=1, defaults={"next_run_at": DUE})
        task()
        barrier = Barrier(2)

        def run():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return daily_summary.enqueue_due_daily_summary(now=DUE)
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(run) for _ in range(2)]
            results = [future.result(timeout=15) for future in futures]
        self.assertEqual(sorted(results), [0, 1])
        self.assertEqual(FeedbackNotification.objects.count(), 1)
