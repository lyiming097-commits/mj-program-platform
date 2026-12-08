import json
from datetime import timedelta
from unittest.mock import Mock, patch

from django.db import transaction
from django.test import TestCase
from django.utils import timezone
from platform_auth.robot_messages import RobotMessageError

from . import price_notifications as notifications, price_releases, price_workflow, views
from .models import ProductArchiveHistory, ProductArchivePriceNotification as Notice, ProductArchivePriceRelease, ProductArchivePriceSubmission, ProductArchivePriceWorkflowSettings as Settings
from .test_price_releases import PriceReleaseFixture
from .test_support import set_business_identity


class PriceReleaseRecipientTests(PriceReleaseFixture, TestCase):
    def configure(self, ids, revision="", org_revision=7, user="ADMIN", **extra):
        payload = {"revision": revision, "orgRevision": org_revision, "releaseRecipients": ids, **extra}
        request = self.factory.put("/", json.dumps(payload), content_type="application/json")
        if user != "ADMIN":
            set_business_identity(request, user)
        with patch.object(views, "get_auth_organization_snapshot", return_value=([], [
            {"userId": "EDITOR", "name": "通知人员"}, {"userId": "OTHER", "name": "其他人员"},
        ], 7)):
            return price_workflow.price_workflow_settings(request)

    def test_settings_are_independent_and_old_owner_updates_preserve_recipients(self):
        record = Settings.objects.create(pk=1, owners={key: [{"id": "OTHER", "name": "其他人员"}] for key in price_workflow.STAGES})
        original_owners = record.owners
        response = self.configure(["EDITOR", "OTHER"], revision=views.item_revision(record))
        self.assertEqual(response.status_code, 200, response.content)
        data = json.loads(response.content)
        self.assertEqual(data["owners"], original_owners)
        self.assertEqual(data["releaseRecipients"], [{"id": "EDITOR", "name": "通知人员"}, {"id": "OTHER", "name": "其他人员"}])
        # The original owner PUT shape remains supported and cannot clear recipients.
        request = self.factory.put("/", json.dumps({"revision": data["revision"], "orgRevision": 7,
            "owners": {key: [] for key in price_workflow.STAGES}}), content_type="application/json")
        with patch.object(views, "get_auth_organization_snapshot", return_value=([], [], 7)):
            response = price_workflow.price_workflow_settings(request)
        self.assertEqual(response.status_code, 200, response.content)
        updated = json.loads(response.content)
        self.assertEqual(updated["releaseRecipients"], data["releaseRecipients"])
        self.assertEqual(self.configure([], revision=updated["revision"]).status_code, 200)
        record.refresh_from_db()
        self.assertEqual(record.release_recipients, [])
        self.assertTrue(ProductArchiveHistory.objects.filter(action="设置发版通知人").exists())
        self.assertFalse(Notice.objects.exists())

    def test_recipients_do_not_receive_stage_authority_and_nonadmins_cannot_configure(self):
        record = Settings.objects.create(pk=1, owners={key: [{"id": "OTHER"}] for key in price_workflow.STAGES})
        self.assertEqual(self.configure(["EDITOR"], revision=views.item_revision(record)).status_code, 200)
        data = json.loads(price_workflow.price_workflow_settings(self.request(user="EDITOR")).content)
        self.assertEqual(data["canOperate"], dict.fromkeys(price_workflow.STAGES, False))
        self.assertFalse(data["canConfigure"])
        self.assertEqual(self.configure([], revision=data["revision"], user="EDITOR").status_code, 403)
        record.refresh_from_db()
        self.assertEqual(record.release_recipients[0]["id"], "EDITOR")

    def test_directory_and_configuration_conflicts_and_invalid_lists_preserve_state(self):
        self.assertEqual(self.configure(["EDITOR"], org_revision=6).status_code, 409)
        for ids in (None, "EDITOR", ["EDITOR", "EDITOR"], [1], [["EDITOR"]], [""]):
            self.assertEqual(self.configure(ids).status_code, 400)
        self.assertEqual(self.configure(["MISSING"]).status_code, 409)
        self.assertEqual(self.configure(["EDITOR"], owners={}).status_code, 400)
        self.assertFalse(Settings.objects.exists())
        response = self.configure(["EDITOR"])
        self.assertEqual(response.status_code, 200)
        revision = json.loads(response.content)["revision"]
        self.assertEqual(self.configure([]).status_code, 409)
        with patch.object(views, "record_archive_history", side_effect=RuntimeError("audit failure")):
            with self.assertRaises(RuntimeError):
                self.configure([], revision=revision)
        self.assertEqual(Settings.objects.get().release_recipients[0]["id"], "EDITOR")


class PriceReleaseNotificationTests(PriceReleaseFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.config = Settings.objects.create(pk=1, release_recipients=[
            {"id": "EDITOR", "name": "通知人员"}, {"id": "ADMIN", "name": "管理员"}, {"id": "EDITOR"},
        ])

    def prepare_release(self):
        self.save_and_include(self.first, a1Approved=2600)
        self.submit()

    def test_cross_domain_publication_is_one_message_per_person_and_uses_actual_changes(self):
        self.save_and_include(self.first, a1Approved=2600)
        self.save_and_include(self.second, a1Approved=2700)
        self.submit()
        third = self.product("合作产品", product_domain="合作设备")
        self.save_and_include(third, a1Approved=2800)
        self.submit(domain="合作设备")
        self.assertFalse(Notice.objects.exists())
        payload = self.confirmation()
        payload["items"][1]["priceInfo"] = {"a1Approved": 2500}  # Reverted item is cleared, not released.
        request = self.request("post", payload)
        request.auth_user_name = "发布<人员>"
        with patch.object(notifications, "RobotMessageClient") as remote:
            response = price_releases.price_release_list(request)
            remote.assert_not_called()
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(json.loads(response.content)["publishedCount"], 2)
        self.assertEqual(ProductArchivePriceRelease.objects.count(), 2)
        rows = list(Notice.objects.all())
        self.assertEqual({row.user_id for row in rows}, {"ADMIN", "EDITOR"})
        self.assertEqual(len(rows), 2)
        self.assertEqual(len({row.event_id for row in rows}), 1)
        self.assertEqual(len({row.message_request_id for row in rows}), 2)
        self.assertTrue(all(row.stage == "release" for row in rows))
        content = rows[0].message["contentHtml"]
        self.assertIn("2 个产品，2 个版本", content)
        self.assertIn("发布&lt;人员&gt;", content)
        self.assertNotIn("2600", content)
        self.assertEqual(self.publish(payload).status_code, 409)
        self.assertEqual(Notice.objects.count(), 2)

    def test_no_configured_recipients_does_not_notify_approvers_or_admins(self):
        self.config.release_recipients = []
        self.config.owners = {"approval": [{"id": "OTHER"}]}
        self.config.save()
        self.prepare_release()
        before = Notice.objects.count()
        self.assertEqual(self.publish().status_code, 200)
        self.assertEqual(Notice.objects.count(), before)
        self.assertFalse(Notice.objects.filter(stage="release").exists())

    def test_conflicts_and_denied_publication_do_not_enqueue(self):
        self.prepare_release()
        old = self.confirmation()
        denied = price_releases.price_release_list(self.request("post", old, user="EDITOR"))
        self.assertEqual(denied.status_code, 403)
        self.save_and_include(self.first, a1Approved=2700)
        self.submit()
        self.assertEqual(self.publish(old).status_code, 409)
        self.assertFalse(Notice.objects.exists())

    def test_clearing_all_changes_never_makes_a_release_notice(self):
        self.prepare_release()
        payload = self.confirmation()
        payload["items"][0]["priceInfo"] = {"a1Approved": 2500}
        response = self.publish(payload)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.content)["publishedCount"], 0)
        self.assertFalse(Notice.objects.exists())
        self.assertFalse(ProductArchivePriceRelease.objects.exists())
        self.assertFalse(ProductArchivePriceSubmission.objects.exists())

    def test_transaction_rollback_removes_prices_versions_and_notices(self):
        self.prepare_release()
        with self.assertRaises(RuntimeError):
            with transaction.atomic():
                self.assertEqual(self.publish().status_code, 200)
                self.assertEqual(Notice.objects.count(), 2)
                raise RuntimeError("rollback")
        self.assertFalse(Notice.objects.exists())
        self.assertFalse(ProductArchivePriceRelease.objects.exists())
        self.assertTrue(ProductArchivePriceSubmission.objects.exists())
        self.first.refresh_from_db()
        self.assertEqual(self.first.payload["priceInfo"]["a1Approved"], 2500)

    def test_audit_or_notice_storage_failure_rolls_back_publication(self):
        self.prepare_release()
        for target, attribute in ((views, "record_archive_mutation"), (Notice.objects, "bulk_create")):
            with patch.object(target, attribute, side_effect=RuntimeError("storage failure")):
                with self.assertRaises(RuntimeError):
                    self.publish()
            self.assertFalse(Notice.objects.exists())
            self.assertFalse(ProductArchivePriceRelease.objects.exists())
            self.assertTrue(ProductArchivePriceSubmission.objects.exists())
            self.first.refresh_from_db()
            self.assertEqual(self.first.payload["priceInfo"]["a1Approved"], 2500)

    def test_release_delivery_reuses_id_and_snapshots_after_timeout(self):
        self.prepare_release()
        self.publish()
        row = Notice.objects.first()
        Notice.objects.exclude(pk=row.pk).delete()
        client = Mock()
        client.send.side_effect = RobotMessageError("timeout", code="ROBOT_RESULT_UNCERTAIN", uncertain=True)
        notifications.dispatch_one(client)
        original = client.send.call_args.kwargs
        self.config.release_recipients = [{"id": "CHANGED"}]
        self.config.save()
        Notice.objects.update(next_attempt_at=timezone.now() - timedelta(seconds=1))
        client.get.return_value = {"status": "accepted"}
        notifications.dispatch_one(client)
        client.get.assert_called_once_with(str(row.message_request_id))
        client.send.assert_called_once()
        self.assertEqual(original["user_ids"], [row.user_id])
        self.assertIn(":release:", original["business_key"])
        row.refresh_from_db()
        self.assertEqual(row.status, "accepted")
