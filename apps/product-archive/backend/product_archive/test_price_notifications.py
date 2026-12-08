import json
from datetime import timedelta
from unittest.mock import Mock, patch

from django.db import transaction
from django.test import TestCase
from django.utils import timezone
from platform_auth.robot_messages import RobotMessageError

from . import price_notifications as notifications, price_submissions, price_workflow, views
from .models import ProductArchivePriceNotification as Notice, ProductArchivePriceWorkflowSettings, ProductArchivePriceSubmission
from .test_price_releases import PriceReleaseFixture


class PriceNotificationTests(PriceReleaseFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.config = ProductArchivePriceWorkflowSettings.objects.create(pk=1, owners={
            "modification": [{"id": "EDITOR"}],
            "validation": [{"id": "00123"}, {"id": "SECOND"}, {"id": "00123"}],
            "approval": [{"id": "APPROVER"}, {"id": "00123"}],
        })

    def stage_submit(self):
        self.save_and_include(self.first, a1Approved=2600)
        self.save_and_include(self.second, a1Approved=2700)
        return self.submit(advance=False)

    def due(self):
        Notice.objects.update(next_attempt_at=timezone.now() - timedelta(seconds=1))

    def test_handoff_notifies_every_next_stage_owner_once_per_batch(self):
        with patch.object(notifications, "RobotMessageClient") as client:
            self.stage_submit()
            rows = list(Notice.objects.order_by("user_id"))
            self.assertEqual([row.user_id for row in rows], ["00123", "SECOND"])
            self.assertEqual(len({row.event_id for row in rows}), 1)
            self.assertEqual(len({row.message_request_id for row in rows}), 2)
            self.assertTrue(all(row.stage == "validation" for row in rows))
            self.assertIn("2 个产品", rows[0].message["contentHtml"])
            self.assertNotIn("2600", json.dumps(rows[0].message))
            self.assertTrue(rows[0].message["buttons"][0]["url"].endswith("?priceStage=validation"))
            self.advance()
            self.assertEqual(set(Notice.objects.filter(stage="approval").values_list("user_id", flat=True)), {"APPROVER", "00123"})
            self.assertEqual(Notice.objects.count(), 4)
            # Enqueue never calls the remote service before transaction commit.
            client.assert_not_called()
            self.publish()
            self.assertEqual(Notice.objects.count(), 4)

    def test_next_stage_owner_who_submits_still_receives_reminder(self):
        self.config.owners["validation"] = [{"id": "EDITOR"}]
        self.config.save()
        self.save_and_include(self.first, user="EDITOR", a1Approved=2600)
        self.submit(user="EDITOR", advance=False)
        self.assertEqual(list(Notice.objects.values_list("user_id", flat=True)), ["EDITOR"])

    def test_no_configured_owners_means_no_broadcast(self):
        self.config.delete()
        self.stage_submit()
        self.advance()
        self.assertFalse(Notice.objects.exists())

    def test_save_read_include_and_exclude_do_not_send(self):
        self.save(self.first, a1Approved=2600)
        self.assertEqual(self.submission_payload()["items"], [])
        self.include(self.first)
        self.assertEqual(self.selection(self.first, action="exclude").status_code, 200)
        self.assertFalse(Notice.objects.exists())
        self.include(self.first)
        self.submit(advance=False)
        count = Notice.objects.count()
        self.assertEqual(self.selection(self.first, "validation", "exclude").status_code, 200)
        self.assertEqual(price_workflow.queue_items(self.request(), "validation"), [])
        self.assertTrue(ProductArchivePriceSubmission.objects.exists())
        self.assertEqual(Notice.objects.count(), count)

    def test_conflict_and_unauthorized_requests_never_enqueue(self):
        self.save_and_include(self.first, a1Approved=2600)
        payload = self.submission_payload()
        self.save_and_include(self.first, a1Approved=2700)
        response = price_submissions.price_submission_list(self.request("post", payload))
        self.assertEqual(response.status_code, 409)
        response = price_submissions.price_submission_list(self.request("post", self.submission_payload(), user="OUTSIDER"))
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Notice.objects.exists())

    def test_retry_of_committed_submission_does_not_make_another_event(self):
        self.save_and_include(self.first, a1Approved=2600)
        payload = self.submission_payload()
        self.submit(payload=payload, advance=False)
        count = Notice.objects.count()
        response = price_submissions.price_submission_list(self.request("post", payload))
        self.assertEqual(response.status_code, 409)
        self.assertEqual(Notice.objects.count(), count)
        self.save_and_include(self.first, a1Approved=2700)
        self.submit(advance=False)
        self.assertEqual(Notice.objects.count(), 2 * count)

    def test_transaction_rollback_discards_handoff_and_reminders(self):
        self.save_and_include(self.first, a1Approved=2600)
        with self.assertRaises(RuntimeError):
            with transaction.atomic():
                self.submit(advance=False)
                self.assertTrue(Notice.objects.exists())
                raise RuntimeError("rollback")
        self.assertFalse(Notice.objects.exists())
        self.assertFalse(ProductArchivePriceSubmission.objects.exists())
        with patch.object(views, "record_archive_mutation", side_effect=RuntimeError("audit failed")):
            with self.assertRaises(RuntimeError):
                self.submit(advance=False)
        self.assertFalse(Notice.objects.exists())

    def test_failed_advance_does_not_notify_approval(self):
        self.stage_submit()
        with patch.object(views, "record_archive_mutation", side_effect=RuntimeError("audit failed")):
            with self.assertRaises(RuntimeError):
                self.advance()
        self.assertFalse(Notice.objects.filter(stage="approval").exists())
        self.assertTrue(ProductArchivePriceSubmission.objects.filter(stage="validation").exists())

    def test_notification_storage_failure_rolls_back_business_submission(self):
        self.save_and_include(self.first, a1Approved=2600)
        with patch.object(Notice.objects, "bulk_create", side_effect=RuntimeError("storage failed")):
            with self.assertRaises(RuntimeError):
                self.submit(advance=False)
        self.assertFalse(ProductArchivePriceSubmission.objects.exists())

    def test_uncertain_result_queries_original_request_then_resends_only_when_missing(self):
        self.stage_submit()
        row = Notice.objects.order_by("id").first()
        Notice.objects.exclude(pk=row.pk).delete()
        client = Mock()
        client.send.side_effect = RobotMessageError("timeout", code="ROBOT_RESULT_UNCERTAIN", uncertain=True)
        self.assertTrue(notifications.dispatch_one(client))
        first_payload = client.send.call_args.kwargs
        row.refresh_from_db()
        self.assertEqual(row.status, "checking")
        # Later owner/price edits cannot change the original recipient or body.
        self.config.owners["validation"] = [{"id": "CHANGED"}]
        self.config.save()
        self.due()
        client.get.side_effect = RobotMessageError("missing", code="NOT_FOUND", status_code=404)
        client.send.side_effect = None
        client.send.return_value = {"status": "accepted"}
        self.assertTrue(notifications.dispatch_one(client))
        client.get.assert_called_once_with(str(row.message_request_id))
        self.assertEqual(client.send.call_args.kwargs, first_payload)
        row.refresh_from_db()
        self.assertEqual(row.status, "accepted")
        self.due()
        self.assertFalse(notifications.dispatch_one(client))

    def test_queued_and_unknown_results_are_never_blindly_resent(self):
        self.stage_submit()
        row = Notice.objects.order_by("id").first()
        Notice.objects.exclude(pk=row.pk).delete()
        client = Mock()
        client.send.return_value = {"status": "sending"}
        notifications.dispatch_one(client)
        self.due()
        client.get.return_value = {"status": "unknown"}
        notifications.dispatch_one(client)
        self.due()
        self.assertFalse(notifications.dispatch_one(client))
        client.send.assert_called_once()
        row.refresh_from_db()
        self.assertEqual(row.status, "unknown")

    def test_disabled_recipient_does_not_block_other_owners(self):
        self.stage_submit()
        client = Mock()
        client.send.side_effect = [RobotMessageError("disabled", code="INVALID_TARGET", status_code=400), {"status": "accepted"}]
        self.assertTrue(notifications.dispatch_one(client))
        self.assertTrue(notifications.dispatch_one(client))
        self.assertEqual(list(Notice.objects.order_by("id").values_list("status", flat=True)), ["failed", "accepted"])

    def test_crashed_lease_is_reconciled_and_active_lease_is_not_claimed(self):
        self.stage_submit()
        row = Notice.objects.order_by("id").first()
        Notice.objects.exclude(pk=row.pk).delete()
        claimed = notifications._claim()
        self.assertEqual(claimed.pk, row.pk)
        self.assertIsNone(notifications._claim())
        Notice.objects.update(lease_until=timezone.now() - timedelta(seconds=1))
        client = Mock()
        client.get.return_value = {"status": "accepted"}
        self.assertTrue(notifications.dispatch_one(client))
        client.get.assert_called_once_with(str(row.message_request_id))
        client.send.assert_not_called()
