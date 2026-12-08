from datetime import date, datetime, timedelta
from unittest.mock import Mock, patch
from unittest import skipUnless
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import uuid

from django.db import close_old_connections, connection, connections
from django.test import TestCase, TransactionTestCase

from . import deadline_extensions as extensions, notifications, task_reminders as reminders, views
from . import tests as fixtures
from .daily_summary import BEIJING
from .models import FeedbackDeadlineExtension, FeedbackItem, FeedbackNotification, FeedbackProcessRecord, FeedbackReminderOperation
from .reminder_calendar import confirmation_due, is_workday, supervisor_ids


def morning(day, hour=9):
    return datetime.combine(date.fromisoformat(day), datetime.min.time(), tzinfo=BEIJING) + timedelta(hours=hour)


ORGANIZATION = ([
    {"deptId": 1, "managerUserIds": ["owner-2"]},
    {"deptId": 2, "parentDeptId": 1},
    {"deptId": 5, "parentDeptId": 2, "managerUserIds": ["owner-2"]},
    {"deptId": 6, "parentDeptId": 2, "managerUserIds": ["other-user"]},
], [
    {"userId": "owner-1", "departmentIds": [6, 5]}, {"userId": "owner-2"},
    {"userId": "other-user"}, {"userId": "creator-1"},
], 7)


class TaskReminderTests(TestCase):
    employees = fixtures.FeedbackItemTests.employees
    setUp = fixtures.FeedbackItemTests.setUp
    request = fixtures.FeedbackItemTests.request
    create_item = fixtures.FeedbackItemTests.create_item
    payload = staticmethod(fixtures.FeedbackItemTests.payload)

    def task(self, **values):
        item = self.create_item(**values)
        FeedbackItem.objects.filter(pk=item.pk).update(created_at=morning("2026-11-16"))
        item.refresh_from_db()
        return item

    def run_day(self, day, hour=9):
        return reminders.enqueue_due_task_reminders(now=morning(day, hour), organization=ORGANIZATION)

    def recipients(self, day, kind=None):
        rows = FeedbackNotification.objects.filter(action="task_reminder", event_key__endswith=day)
        if kind:
            rows = rows.filter(event_key__startswith=f"task-reminder:{kind}:")
        return set(rows.values_list("user_id", flat=True))

    def act(self, item, action="request", user="owner-1", day="2026-11-16", **values):
        item.refresh_from_db()
        body = {"action": action, "requestId": str(uuid.uuid4()), "expectedUpdatedAt": item.updated_at.isoformat(), **values}
        pending = item.deadline_extensions.filter(status="pending").first()
        if pending and action != "request":
            body.setdefault("extensionId", str(pending.pk)); body.setdefault("revision", str(pending.revision))
        request = self.request("post", f"/api/feedback/items/{item.pk}/deadline-extension", body, user_id=user)
        with patch("django.utils.timezone.now", return_value=morning(day)), \
             patch.object(extensions, "get_auth_organization_snapshot", return_value=ORGANIZATION):
            response = extensions.deadline_extensions(request, item.pk)
        return response, body

    def test_workday_boundary_holidays_adjusted_weekend_and_nonworkday_creation(self):
        self.assertFalse(confirmation_due(morning("2026-11-16"), date(2026, 11, 17)))
        self.assertTrue(confirmation_due(morning("2026-11-16"), date(2026, 11, 18)))
        self.assertFalse(is_workday(date(2026, 10, 1)))
        self.assertTrue(is_workday(date(2026, 10, 10)))
        self.assertFalse(confirmation_due(morning("2026-11-21"), date(2026, 11, 24)))
        self.assertTrue(confirmation_due(morning("2026-11-21"), date(2026, 11, 25)))

    def test_deepest_department_numeric_tie_parent_fallback_and_self_skip(self):
        self.assertEqual(supervisor_ids("owner-1", *ORGANIZATION[:2]), {"owner-2"})
        departments = [dict(row) for row in ORGANIZATION[0]]
        departments[2]["managerUserIds"] = ["owner-1"]
        self.assertEqual(supervisor_ids("owner-1", departments, ORGANIZATION[1]), {"owner-2"})
        # Sorting department ID numerically means 5 precedes 10.
        departments.append({"deptId": 10, "parentDeptId": 2, "managerUserIds": ["other-user"]})
        employees = [{"userId": "owner-1", "departmentIds": [10, 5]}, *ORGANIZATION[1][1:]]
        self.assertEqual(supervisor_ids("owner-1", departments, employees), {"owner-2"})

    def test_pool_third_working_morning_next_workday_leader_and_daily_dedup(self):
        self.task()
        self.assertEqual(self.run_day("2026-11-17"), 0)
        self.assertEqual(self.run_day("2026-11-18", 8), 0)
        self.assertEqual(self.run_day("2026-11-18"), 1)
        self.assertEqual(self.run_day("2026-11-18"), 0)
        self.assertEqual(self.recipients("2026-11-18"), {"owner-1"})
        self.assertEqual(self.run_day("2026-11-19"), 2)
        self.assertEqual(self.recipients("2026-11-19"), {"owner-1", "owner-2"})
        self.run_day("2026-11-20")
        self.assertEqual(self.recipients("2026-11-20"), {"owner-1", "owner-2"})
        self.assertEqual(self.run_day("2026-11-21"), 0)

    def test_late_first_run_notifies_assignee_before_escalating(self):
        self.task()
        self.run_day("2026-11-20")
        self.assertEqual(self.recipients("2026-11-20"), {"owner-1"})
        self.run_day("2026-11-23")
        self.assertEqual(self.recipients("2026-11-23"), {"owner-1", "owner-2"})

    def test_pending_completion_and_abort_only_notify_creator(self):
        self.task(workflow_stage="completed")
        aborted = self.task(workflow_stage="processing")
        record = FeedbackProcessRecord.objects.create(item=aborted, action="abort_requested", from_stage="processing", to_stage="processing")
        FeedbackProcessRecord.objects.filter(pk=record.pk).update(created_at=morning("2026-11-16"))
        aborted.pending_abort_record = record; aborted.save()
        for day in ("2026-11-18", "2026-11-19", "2026-11-20"):
            self.run_day(day)
            self.assertEqual(self.recipients(day), {"creator-1"})

    def test_existing_intervention_only_notifies_designated_leader(self):
        item = self.task(workflow_stage="leader_intervention", intervention_user_id="other-user")
        self.run_day("2026-11-18"); self.run_day("2026-11-19")
        self.assertEqual(self.recipients("2026-11-19"), {"other-user"})
        item.refresh_from_db(); self.assertEqual(item.workflow_stage, "leader_intervention")

    def test_overdue_notices_and_extension_waiting_daily_creator_then_all_three(self):
        item = self.task(workflow_stage="processing", expected_completion_date=date(2026, 11, 17))
        self.run_day("2026-11-18")
        self.assertEqual(self.recipients("2026-11-18"), {"owner-1"})
        response, _ = self.act(item, date="2026-11-25", day="2026-11-18")
        self.assertEqual(response.status_code, 200, self.payload(response))
        self.run_day("2026-11-19")
        self.assertEqual(self.recipients("2026-11-19"), {"creator-1"})
        self.run_day("2026-11-20")
        self.assertEqual(self.recipients("2026-11-20"), {"creator-1", "owner-1", "owner-2"})
        item.refresh_from_db(); self.assertEqual(item.workflow_stage, "processing")

    def test_rejection_stays_pending_does_not_restart_timer_then_leader_can_approve(self):
        item = self.task(workflow_stage="processing", expected_completion_date=date(2026, 11, 15))
        self.assertEqual(self.act(item, date="2026-11-23")[0].status_code, 200)
        response, _ = self.act(item, "approve", user="owner-2", day="2026-11-17")
        self.assertEqual(response.status_code, 403)
        response, _ = self.act(item, "reject", user="creator-1", day="2026-11-17", reason="日期需要再协调")
        self.assertEqual(response.status_code, 200, self.payload(response))
        extension = item.deadline_extensions.get(); self.assertEqual(extension.status, "pending")
        self.assertEqual(extension.created_at, morning("2026-11-16"))
        response, _ = self.act(item, "approve", user="other-user", day="2026-11-18")
        self.assertEqual(response.status_code, 403)
        response, _ = self.act(item, "approve", user="owner-2", day="2026-11-18")
        self.assertEqual(response.status_code, 200, self.payload(response))
        item.refresh_from_db(); extension.refresh_from_db()
        self.assertEqual((item.workflow_stage, item.estimated_completion_date), ("processing", date(2026, 11, 23)))
        self.assertEqual(item.expected_completion_date, date(2026, 11, 15))
        self.assertEqual(extension.status, "approved")
        self.run_day("2026-11-19"); self.assertEqual(self.recipients("2026-11-19"), set())
        self.run_day("2026-11-24"); self.assertEqual(self.recipients("2026-11-24"), {"owner-1"})
        self.run_day("2026-11-25"); self.assertEqual(self.recipients("2026-11-25"), {"owner-1", "owner-2"})

    def test_creator_can_approve_without_waiting_and_future_reapplications_use_same_rules(self):
        item = self.task(workflow_stage="processing", expected_completion_date=date(2026, 11, 15))
        self.act(item, date="2026-11-23")
        response, _ = self.act(item, "approve", user="creator-1")
        self.assertEqual(response.status_code, 200, self.payload(response))
        response, _ = self.act(item, date="2026-11-27", day="2026-11-24")
        self.assertEqual(response.status_code, 200, self.payload(response))
        self.assertEqual(item.deadline_extensions.filter(status="pending").count(), 1)

    def test_leader_recognition_opens_at_the_third_working_morning(self):
        item = self.task(workflow_stage="processing")
        self.act(item, date="2026-11-23")
        with patch("django.utils.timezone.now", return_value=morning("2026-11-18", 8)), \
             patch.object(extensions, "get_auth_organization_snapshot", return_value=ORGANIZATION):
            self.assertFalse(extensions.serialized(item, "owner-2")["canApprove"])
        with patch("django.utils.timezone.now", return_value=morning("2026-11-18")), \
             patch.object(extensions, "get_auth_organization_snapshot", return_value=ORGANIZATION):
            self.assertTrue(extensions.serialized(item, "owner-2")["canApprove"])

    def test_request_and_decision_retries_are_idempotent_and_payload_bound(self):
        item = self.task(workflow_stage="processing")
        response, body = self.act(item, date="2026-11-23")
        self.assertEqual(response.status_code, 200)
        response, _ = self.act(item, **body)
        self.assertEqual(response.status_code, 200, self.payload(response))
        self.assertTrue(self.payload(response)["replayed"])
        self.assertEqual(item.deadline_extensions.count(), 1)
        self.assertEqual(item.process_records.count(), 1)
        body["date"] = "2026-11-24"
        self.assertEqual(self.act(item, **body)[0].status_code, 409)

    def test_invalid_unauthorized_duplicate_or_stale_requests_have_no_partial_writes(self):
        item = self.task(workflow_stage="processing", expected_completion_date=date(2026, 11, 17))
        for user, value, status in (("other-user", "2026-11-23", 403), ("owner-1", "2026-02-30", 400),
                                    ("owner-1", "2026-11-15", 400)):
            self.assertEqual(self.act(item, user=user, date=value)[0].status_code, status)
        self.assertFalse(item.deadline_extensions.exists())
        self.assertFalse(FeedbackReminderOperation.objects.exists())
        self.act(item, date="2026-11-23")
        self.assertEqual(self.act(item, date="2026-11-24")[0].status_code, 409)
        self.assertEqual(self.act(item, "approve", user="creator-1", revision="999")[0].status_code, 409)

    def test_completion_during_approval_closes_extension_and_cancels_unsent_prompts(self):
        item = self.task(workflow_stage="processing", expected_completion_date=date(2026, 11, 15))
        self.act(item, date="2026-11-23")
        self.run_day("2026-11-18")
        request = self.request("post", f"/api/feedback/items/{item.pk}/process-records", {
            "action": "completed", "expectedWorkflowStage": "processing", "contentHtml": "<p>已完成</p>"}, user_id="owner-1")
        with patch("django.utils.timezone.now", return_value=morning("2026-11-18")):
            response = views.feedback_item_process_records(request, item.pk)
        self.assertEqual(response.status_code, 201, self.payload(response))
        item.refresh_from_db()
        self.assertEqual(item.workflow_stage, "completed")
        self.assertEqual(item.deadline_extensions.get().status, "closed")
        self.assertFalse(FeedbackNotification.objects.filter(action="task_reminder").exclude(status="cancelled").exists())
        self.assertEqual(self.act(item, "approve", user="creator-1")[0].status_code, 409)
        self.run_day("2026-11-19"); self.assertEqual(self.recipients("2026-11-19"), set())
        self.run_day("2026-11-20"); self.assertEqual(self.recipients("2026-11-20"), {"creator-1"})

    def test_transaction_failure_rolls_back_extension_record_history_and_receipt(self):
        item = self.task(workflow_stage="processing")
        with patch.object(views, "_create_feedback_history", side_effect=RuntimeError("database failure")):
            with self.assertRaises(RuntimeError):
                self.act(item, date="2026-11-23")
        self.assertFalse(item.deadline_extensions.exists())
        self.assertFalse(item.process_records.exists())
        self.assertFalse(FeedbackReminderOperation.objects.exists())

    def test_finished_or_holiday_queued_notices_are_not_sent(self):
        item = self.task()
        self.run_day("2026-11-18")
        row = FeedbackNotification.objects.get()
        FeedbackItem.objects.filter(pk=item.pk).update(workflow_stage="completed")
        client = Mock()
        with patch("django.utils.timezone.now", return_value=morning("2026-11-18")):
            self.assertTrue(notifications.dispatch_one(client))
        client.send.assert_not_called()
        row.refresh_from_db(); self.assertEqual(row.status, "cancelled")

    def test_queued_notice_rechecks_current_recipient_and_holiday_before_sending(self):
        item = self.task()
        self.run_day("2026-11-18")
        row = FeedbackNotification.objects.get()
        FeedbackItem.objects.filter(pk=item.pk).update(assignee_user_id="owner-2")
        with patch("django.utils.timezone.now", return_value=morning("2026-11-18")), \
             patch.object(reminders, "get_auth_organization_snapshot", return_value=ORGANIZATION):
            self.assertFalse(reminders.delivery_current(row))
        FeedbackItem.objects.filter(pk=item.pk).update(assignee_user_id="owner-1")
        with patch("django.utils.timezone.now", return_value=morning("2026-11-21")):
            self.assertFalse(reminders.delivery_current(row))

    def test_approved_and_superseded_extension_cards_are_not_delivered(self):
        item = self.task(workflow_stage="processing")
        self.act(item, date="2026-11-23")
        self.run_day("2026-11-18")
        row = FeedbackNotification.objects.filter(user_id="creator-1").get()
        response, _ = self.act(item, "approve", user="creator-1", day="2026-11-18")
        self.assertEqual(response.status_code, 200)
        row.refresh_from_db(); self.assertEqual(row.status, "cancelled")
        self.act(item, date="2026-11-27", day="2026-11-18")
        with patch("django.utils.timezone.now", return_value=morning("2026-11-18")):
            self.assertFalse(reminders.delivery_current(row))


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL row locks")
class ConcurrentTaskReminderTests(TransactionTestCase):
    employees = fixtures.FeedbackItemTests.employees
    setUp = fixtures.FeedbackItemTests.setUp
    request = fixtures.FeedbackItemTests.request
    create_item = fixtures.FeedbackItemTests.create_item
    payload = staticmethod(fixtures.FeedbackItemTests.payload)

    def race(self, first, second):
        barrier = Barrier(2)
        def run(callback):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return callback()
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [executor.submit(run, callback) for callback in (first, second)]
            return [future.result(timeout=30) for future in futures]

    def extension_request(self, item, user, payload):
        request = self.request("post", f"/api/feedback/items/{item.pk}/deadline-extension", payload, user_id=user)
        return extensions.deadline_extensions(request, item.pk).status_code

    def test_concurrent_requests_create_one_pending_action(self):
        item = self.create_item(workflow_stage="processing")
        payload = {"action": "request", "date": (date.today() + timedelta(days=30)).isoformat(),
                   "expectedUpdatedAt": item.updated_at.isoformat()}
        statuses = self.race(*[lambda: self.extension_request(item, "owner-1", {**payload, "requestId": str(uuid.uuid4())}) for _ in range(2)])
        self.assertEqual(sorted(statuses), [200, 409])
        self.assertEqual(item.deadline_extensions.count(), 1)
        self.assertEqual(item.process_records.count(), 1)

    def test_duplicate_operation_is_replayed_under_task_lock(self):
        item = self.create_item(workflow_stage="processing")
        payload = {"action": "request", "date": (date.today() + timedelta(days=30)).isoformat(),
                   "expectedUpdatedAt": item.updated_at.isoformat(), "requestId": str(uuid.uuid4())}
        callback = lambda: self.extension_request(item, "owner-1", payload)
        self.assertEqual(self.race(callback, callback), [200, 200])
        self.assertEqual(item.process_records.count(), 1)
        self.assertEqual(FeedbackReminderOperation.objects.count(), 1)

    def test_approval_and_completion_cannot_leave_a_pending_extension(self):
        item = self.create_item(workflow_stage="processing")
        pending = FeedbackDeadlineExtension.objects.create(item=item, requested_by="owner-1", requested_date=date(2026, 12, 1))
        payload = {"action": "approve", "extensionId": str(pending.pk), "revision": "1",
                   "expectedUpdatedAt": item.updated_at.isoformat(), "requestId": str(uuid.uuid4())}
        def complete():
            request = self.request("post", "/process-records", {"action": "completed", "expectedWorkflowStage": "processing",
                "contentHtml": "<p>已完成</p>"}, user_id="owner-1")
            return views.feedback_item_process_records(request, item.pk).status_code
        statuses = self.race(lambda: self.extension_request(item, "creator-1", payload), complete)
        self.assertIn(statuses[0], [200, 409])
        self.assertEqual(statuses[1], 201)
        item.refresh_from_db(); pending.refresh_from_db()
        self.assertEqual(item.workflow_stage, "completed")
        self.assertIn(pending.status, ["approved", "closed"])
        self.assertFalse(item.deadline_extensions.filter(status="pending").exists())

    def test_concurrent_schedulers_only_enqueue_one_card_per_recipient(self):
        item = self.create_item()
        FeedbackItem.objects.filter(pk=item.pk).update(created_at=morning("2026-11-16"))
        from .models import FeedbackReminderSchedule
        FeedbackReminderSchedule.objects.create(pk=1)
        callback = lambda: reminders.enqueue_due_task_reminders(now=morning("2026-11-18"), organization=ORGANIZATION)
        self.assertEqual(sorted(self.race(callback, callback)), [0, 1])
        self.assertEqual(FeedbackNotification.objects.filter(action="task_reminder").count(), 1)
