import importlib
import json
from types import SimpleNamespace
from unittest.mock import patch
from django.apps import apps
from django.test import Client, TestCase

from . import price_workflow as workflow, price_releases, price_modifications, views
from .models import ProductArchivePriceSubmission, ProductArchivePriceModification, ProductArchivePriceWorkflowSettings, ProductArchivePriceRelease, ProductArchiveHistory
from .test_price_releases import PriceReleaseFixture
from .test_support import set_business_identity


class PriceWorkflowTests(PriceReleaseFixture, TestCase):
    def queue(self, stage="validation", user="ADMIN"):
        response = workflow.price_workflow_queue(self.request(data={"stage": stage}, user=user))
        self.assertEqual(response.status_code, 200, response.content)
        return json.loads(response.content)["items"]

    def edit(self, item, prices, user="ADMIN", **extra):
        req = self.factory.patch("/", json.dumps({"stage": item["stage"], "revision": item["revision"],
            "productRevision": item["productRevision"], "priceInfo": prices, **extra}), content_type="application/json")
        if user != "ADMIN":
            set_business_identity(req, user)
        return workflow.price_workflow_queue_detail(req, item["productId"])

    def transfer(self, items=None, user="ADMIN"):
        items = self.queue() if items is None else items
        return workflow.price_workflow_advance(self.request("post", {"items": [{key: item[key] for key in ("productId", "revision", "productRevision")} for item in items]}, user=user))

    def configure(self, owners, revision="", org_revision=7, user="ADMIN"):
        req = self.factory.put("/", json.dumps({"revision": revision, "orgRevision": org_revision, "owners": owners}), content_type="application/json")
        if user != "ADMIN":
            set_business_identity(req, user)
        with patch.object(views, "get_auth_organization_snapshot", return_value=([], [{"userId": "EDITOR", "name": "价格负责人"}, {"userId": "OTHER", "name": "其他人员"}], 7)):
            return workflow.price_workflow_settings(req)

    def test_three_stages_cannot_skip_validation_and_only_final_step_publishes(self):
        self.save_and_include(self.first, a1Approved=2600)
        self.submit(advance=False)
        self.assertEqual(len(self.queue()), 1)
        self.assertEqual(self.pending(), [])
        row = self.queue()[0]
        premature = {"items": [{**{key: row[key] for key in ("productId", "revision", "productRevision")}, "priceInfo": {}}]}
        self.assertEqual(self.publish(premature).status_code, 409)
        self.assertEqual(self.transfer().status_code, 200)
        self.assertEqual(self.queue(), [])
        self.assertEqual(len(self.pending()), 1)
        self.first.refresh_from_db()
        self.assertEqual(self.first.payload["priceInfo"]["a1Approved"], 2500)
        self.assertFalse(ProductArchivePriceRelease.objects.exists())
        self.assertEqual(self.publish().status_code, 200)
        self.first.refresh_from_db()
        self.assertEqual(self.first.payload["priceInfo"]["a1Approved"], "2600.00")
        self.assertTrue(ProductArchiveHistory.objects.filter(action="价格校验提交审核").exists())

    def test_validation_edits_do_not_resubmit_original_draft_or_create_reverse_changes(self):
        self.save_and_include(self.first, bomPrice=1100, a1Approved=2600)
        self.submit(advance=False)
        self.assertEqual(self.edit(self.queue()[0], {"bomPrice": 1200}).status_code, 200)
        self.assertEqual(self.submission_payload()["items"], [])
        self.save(self.first, a1Approved=2700)  # Unsubmitted later edit, original BOM still 1100.
        self.assertEqual(self.transfer().status_code, 200)
        self.assertEqual(self.publish().status_code, 200)
        self.assertEqual(ProductArchivePriceModification.objects.get(product=self.first).price_info, {"a1Approved": "2700.00"})
        self.first.refresh_from_db()
        self.assertEqual(self.first.payload["priceInfo"]["bomPrice"], "1200.00")

    def test_resubmission_returns_product_to_validation_and_invalidates_open_approval(self):
        self.save_and_include(self.first, a1Approved=2600)
        self.submit()
        old = self.confirmation()
        self.save_and_include(self.first, a1Approved=2700)
        self.submit(advance=False)
        self.assertEqual(self.pending(), [])
        self.assertEqual(self.publish(old).status_code, 409)
        self.assertEqual(self.queue()[0]["after"]["a1Approved"], "2700.00")

    def test_transfer_requires_complete_current_set_and_rolls_back_audit_failure(self):
        self.save_and_include(self.first, a1Approved=2600)
        self.submit(advance=False)
        stale = self.queue()
        self.save_and_include(self.second, a1Approved=2700)
        self.submit(advance=False)
        self.assertEqual(self.transfer(stale).status_code, 409)
        stale = self.queue()
        self.assertEqual(self.edit(stale[0], {"a1Approved": 2800}).status_code, 200)
        self.assertEqual(self.transfer(stale).status_code, 409)
        with patch.object(views, "record_archive_mutation", side_effect=RuntimeError("audit failed")):
            with self.assertRaises(RuntimeError):
                self.transfer()
        self.assertEqual(len(self.queue()), 2)
        self.assertEqual(self.pending(), [])

    def test_owners_gate_operations_without_expanding_domain_or_field_permissions(self):
        owners = {"modification": [{"id": "OTHER"}], "validation": [{"id": "EDITOR"}], "approval": [{"id": "EDITOR"}]}
        ProductArchivePriceWorkflowSettings.objects.create(pk=1, owners=owners)
        self.save_and_include(self.first, a1Approved=2600, bomPrice=1100)
        self.submit(advance=False)
        data = json.loads(workflow.price_workflow_settings(self.request(user="EDITOR")).content)
        self.assertEqual(data["canOperate"], {"modification": False, "validation": True, "approval": True})
        req = set_business_identity(self.factory.patch("/", json.dumps({"revision": "", "productRevision": views.item_revision(self.second), "priceInfo": {"a1Approved": 2600}}), content_type="application/json"), "EDITOR")
        self.assertEqual(price_modifications.price_modification_detail(req, self.second.pk).status_code, 403)
        row = self.queue(user="EDITOR")[0]
        self.assertEqual(self.edit(row, {"a1Approved": 2650}, user="EDITOR").status_code, 200)
        self.editor.field_permissions["priceInfo.bomPrice"] = "readonly"
        self.editor.save()
        self.assertFalse(self.queue(user="EDITOR")[0]["canEdit"])
        self.assertEqual(self.transfer(user="EDITOR").status_code, 403)
        self.assertEqual(self.edit(self.queue()[0], {"bomPrice": 1200}, user="EDITOR").status_code, 403)
        self.editor.field_permissions["priceInfo.bomPrice"] = "edit"
        self.editor.save()
        self.assertEqual(self.transfer(user="EDITOR").status_code, 200)
        proxy = self.request("post", self.confirmation(), user="OTHER")
        proxy.auth_is_proxy, proxy.auth_actor_user_id = True, "EDITOR"
        self.assertEqual(price_releases.price_release_list(proxy).status_code, 403)
        proxy = self.request("post", self.confirmation(), user="EDITOR")
        proxy.auth_is_proxy, proxy.auth_actor_user_id = True, "OTHER"
        self.assertEqual(price_releases.price_release_list(proxy).status_code, 200)
        self.assertEqual(self.queue(user="OUTSIDER"), [])

    def test_settings_require_admin_and_configuration_and_organization_revisions(self):
        owners = {"modification": [], "validation": ["EDITOR"], "approval": ["EDITOR"]}
        self.assertEqual(self.configure(owners, user="EDITOR").status_code, 403)
        self.assertEqual(self.configure(owners, org_revision=6).status_code, 409)
        self.assertFalse(ProductArchivePriceWorkflowSettings.objects.exists())
        response = self.configure(owners)
        self.assertEqual(response.status_code, 200, response.content)
        data = json.loads(response.content)
        self.assertEqual(data["owners"]["validation"], [{"id": "EDITOR", "name": "价格负责人"}])
        self.assertEqual(self.configure(owners).status_code, 409)
        owners["approval"] = ["MISSING"]
        self.assertEqual(self.configure(owners, revision=data["revision"]).status_code, 409)
        owners["approval"] = []
        with patch.object(views, "record_archive_history", side_effect=RuntimeError("audit failed")):
            with self.assertRaises(RuntimeError):
                self.configure(owners, revision=data["revision"])
        self.assertEqual(ProductArchivePriceWorkflowSettings.objects.get().owners["approval"], [{"id": "EDITOR", "name": "价格负责人"}])

    def test_stale_formal_price_requires_explicit_recheck_before_transfer(self):
        self.save_and_include(self.first, a1Approved=2600, bomPrice=1100)
        self.submit(advance=False)
        self.first.payload["priceInfo"]["bomPrice"] = 1050
        self.first.save()
        row = self.queue()[0]
        self.assertTrue(row["sourceChanged"])
        self.assertEqual(self.transfer().status_code, 409)
        self.assertEqual(self.edit(row, {"bomPrice": 1150}).status_code, 409)
        self.assertEqual(self.edit(row, {"bomPrice": 1150}, confirmSourceChange=True).status_code, 409)
        self.assertEqual(self.edit(row, {"bomPrice": 1150, "a1Approved": 2600}, confirmSourceChange=True).status_code, 200)
        self.assertEqual(self.transfer().status_code, 200)
        self.assertEqual(self.publish().status_code, 200)

    def test_migration_preserves_existing_queue_and_moves_it_into_validation(self):
        self.save_and_include(self.first, a1Approved=2600)
        self.submit(advance=False)
        ProductArchivePriceSubmission.objects.update(draft_price_info={})
        migration = importlib.import_module("product_archive.migrations.0076_price_workflow")
        migration.copy_draft_snapshot(apps, SimpleNamespace(connection=SimpleNamespace(alias="default")))
        row = ProductArchivePriceSubmission.objects.get()
        self.assertEqual(row.stage, "validation")
        self.assertEqual(row.draft_price_info, row.price_info)
        self.assertEqual(len(self.queue()), 1)
        self.assertEqual(self.pending(), [])

    def test_routes_remain_authenticated(self):
        for path in ("settings/", "queue/?stage=validation", "queue/1/", "advance/"):
            self.assertEqual(Client().get(f"/api/product-archive/price-workflow/{path}").status_code, 401)
