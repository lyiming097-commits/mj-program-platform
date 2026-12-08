from datetime import date, datetime
from unittest.mock import patch

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase

from . import views
from .models import FeedbackHistory, FeedbackNotification
from . import tests as fixtures


class EstimatedCompletionTests(TestCase):
    employees = fixtures.FeedbackItemTests.employees
    setUp = fixtures.FeedbackItemTests.setUp
    request = fixtures.FeedbackItemTests.request
    create_item = fixtures.FeedbackItemTests.create_item
    payload = staticmethod(fixtures.FeedbackItemTests.payload)
    snapshot = fixtures.FeedbackItemTests.snapshot

    def accept(self, item, estimate="2026-12-03", **extra):
        user_id = extra.pop("user_id", "owner-1")
        return views.feedback_item_process_records(self.request(
            "post", f"/api/feedback/items/{item.pk}/process-records",
            {"action": "accepted", "contentHtml": "", "expectedWorkflowStage": "review",
             "estimatedCompletionDate": estimate, **extra}, user_id=user_id,
        ), item.pk)

    def test_accept_saves_date_audit_and_first_timestamp(self):
        original = datetime.fromisoformat("2026-10-01T02:03:04+00:00")
        item = self.create_item(expected_completion_date=date(2026, 12, 1), accepted_at=original)
        response = self.accept(item, expectedCompletionDate="2026-12-01", estimatedDelayDays=999)
        self.assertEqual(response.status_code, 201, self.payload(response))
        data = self.payload(response)
        self.assertEqual(data["item"]["estimatedCompletionDate"], "2026-12-03")
        self.assertEqual(data["item"]["estimatedDelayDays"], 2)
        self.assertEqual(data["item"]["acceptedAt"], original.isoformat())
        self.assertIn("预计延期：2 天", data["record"]["contentHtml"])
        history = FeedbackHistory.objects.filter(item_id=item.pk).latest("pk")
        self.assertEqual(history.after_values["estimatedCompletionDate"], "2026-12-03")
        self.assertEqual(history.after_values["estimatedDelayDays"], "2 天")
        item.refresh_from_db()
        self.assertEqual(item.estimated_completion_date, date(2026, 12, 3))
        retry = self.accept(item, "2027-01-01")
        self.assertEqual(retry.status_code, 409)
        item.refresh_from_db()
        self.assertEqual(item.estimated_completion_date, date(2026, 12, 3))

    def test_empty_and_invalid_dates_have_no_side_effects(self):
        item = self.create_item()
        for invalid in ("", None, True, 20261203, [], {}, "2026-02-30", "0000-01-01", "2026/12/03", "20261203", "2026-1-1", "2026-12-03T00:00:00Z"):
            with self.subTest(invalid=invalid):
                response = self.accept(item, invalid)
                self.assertEqual(response.status_code, 400, self.payload(response))
        item.refresh_from_db()
        self.assertEqual(item.workflow_stage, "review")
        self.assertIsNone(item.accepted_at)
        self.assertIsNone(item.estimated_completion_date)
        self.assertFalse(item.process_records.exists())
        self.assertFalse(FeedbackHistory.objects.filter(item_id=item.pk).exists())
        self.assertFalse(FeedbackNotification.objects.filter(item_id=item.pk).exists())

    def test_delay_uses_calendar_dates_and_missing_dates_stay_unknown(self):
        for expected, estimate, delay in (("2024-02-28", "2024-03-01", 2), ("2026-12-31", "2027-01-01", 1), ("2026-12-03", "2026-12-03", 0), ("2026-12-04", "2026-12-03", 0), (None, "2026-12-03", None)):
            with self.subTest(expected=expected, estimate=estimate):
                item = self.create_item(expected_completion_date=date.fromisoformat(expected) if expected else None)
                response = self.accept(item, estimate)
                self.assertEqual(response.status_code, 201)
                self.assertEqual(self.payload(response)["item"]["estimatedDelayDays"], delay)
        old = self.create_item(expected_completion_date=date(2026, 12, 1))
        data = views._serialize_feedback_item(old)
        self.assertEqual(data["estimatedCompletionDate"], "")
        self.assertIsNone(data["estimatedDelayDays"])

    def test_authorization_changed_deadline_and_transaction_failure_preserve_task(self):
        item = self.create_item(expected_completion_date=date(2026, 12, 1))
        denied = self.accept(item, user_id="other-user")
        self.assertEqual(denied.status_code, 403)
        changed = self.accept(item, expectedCompletionDate="2026-11-30")
        self.assertEqual(changed.status_code, 409)
        self.assertEqual(self.payload(changed)["code"], "EXPECTED_COMPLETION_DATE_CHANGED")
        with patch("feedback_api.views.enqueue_process_notification", side_effect=RuntimeError("queue failure")):
            with self.assertRaises(RuntimeError):
                self.accept(item)
        item.refresh_from_db()
        self.assertIsNone(item.estimated_completion_date)
        self.assertIsNone(item.accepted_at)
        self.assertEqual(item.workflow_stage, "review")
        self.assertFalse(item.process_records.exists())
        self.assertFalse(FeedbackHistory.objects.filter(item_id=item.pk).exists())

    def test_general_edit_cannot_overwrite_estimate_and_expected_date_recalculates_delay(self):
        item = self.create_item(expected_completion_date=date(2026, 12, 1), estimated_completion_date=date(2026, 12, 3))
        with patch("feedback_api.views.get_auth_organization_snapshot", return_value=self.snapshot()):
            response = views.feedback_item(self.request("patch", f"/api/feedback/items/{item.pk}", {
                "title": "更新标题", "orgRevision": "7", "expectedCompletionDate": "2026-12-02",
                "estimatedCompletionDate": "2030-01-01", "estimated_completion_date": None, "estimatedDelayDays": 100,
            }), item.pk)
        self.assertEqual(response.status_code, 200, self.payload(response))
        item.refresh_from_db()
        self.assertEqual(item.estimated_completion_date, date(2026, 12, 3))
        self.assertEqual(self.payload(response)["item"]["estimatedDelayDays"], 1)


class EstimatedCompletionMigrationTests(TransactionTestCase):
    def test_upgrade_keeps_existing_dates_and_leaves_estimate_empty(self):
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        previous = [("feedback_api", "0033_feedbackitem_accepted_at")]
        try:
            executor.migrate(previous)
            old_apps = executor.loader.project_state(previous).apps
            old_item = old_apps.get_model("feedback_api", "FeedbackItem").objects.create(
                title="历史任务", detail_html="<p>保留详情</p>",
                assignee_user_id="owner-1", assignee_name="负责人", creator_user_id="creator-1", creator_name="发起人",
                expected_completion_date=date(2026, 12, 1), accepted_at=datetime.fromisoformat("2026-11-17T01:02:03+00:00"),
                workflow_stage="processing",
            )
            executor = MigrationExecutor(connection)
            executor.migrate(latest)
            new_apps = executor.loader.project_state(latest).apps
            current = new_apps.get_model("feedback_api", "FeedbackItem").objects.get(pk=old_item.pk)
            self.assertIsNone(current.estimated_completion_date)
            self.assertEqual(current.expected_completion_date, old_item.expected_completion_date)
            self.assertEqual(current.accepted_at, old_item.accepted_at)
            self.assertEqual(current.workflow_stage, "processing")
            self.assertEqual(current.detail_html, old_item.detail_html)
        finally:
            MigrationExecutor(connection).migrate(latest)
