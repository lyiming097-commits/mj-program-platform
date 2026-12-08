import json
from unittest.mock import patch

from django.test import TestCase

from . import price_workflow as workflow, price_submissions, views
from .models import ProductArchivePriceSubmission as Submission, ProductArchivePriceModification as Draft, ProductArchivePriceNotification as Notice, ProductArchivePriceWorkflowSettings as Settings
from .test_price_releases import PriceReleaseFixture
from .test_support import set_business_identity


class PriceStageCatalogTests(PriceReleaseFixture, TestCase):
    def catalog(self, stage, user="ADMIN", products=None):
        ids = [row.pk for row in (products if products is not None else [self.first, self.second])]
        response = workflow.price_workflow_queue(self.request(data={"stage": stage, "productIds": ",".join(map(str, ids))}, user=user))
        self.assertEqual(response.status_code, 200, response.content)
        return json.loads(response.content)["items"]

    def edit(self, item, prices, user="ADMIN", **extra):
        payload = {"stage": item["stage"], "revision": item["revision"], "productRevision": item["productRevision"], "priceInfo": prices, **extra}
        request = self.factory.patch("/", json.dumps(payload), content_type="application/json")
        if user != "ADMIN":
            set_business_identity(request, user)
        return workflow.price_workflow_queue_detail(request, item["productId"])

    def edit_and_include(self, item, prices, user="ADMIN", **extra):
        response = self.edit(item, prices, user=user, **extra)
        if response.status_code == 200:
            from .models import ProductArchiveProduct
            self.include(ProductArchiveProduct.objects.get(pk=item["productId"]), item["stage"], user=user)
        return response

    def test_catalog_contains_unsubmitted_products_and_confirmation_contains_only_stage_changes(self):
        original_revision = views.item_revision(self.first)
        for stage in ("validation", "approval"):
            items = self.catalog(stage)
            self.assertEqual([row["productId"] for row in items], [self.first.pk, self.second.pk])
            self.assertTrue(all(not row["pending"] and row["canEdit"] and not row["changedKeys"] for row in items))
            self.assertEqual(workflow.queue_items(self.request(), stage), [])
            self.assertEqual(self.edit(items[0], {"a1Approved": 2500}).status_code, 200)
            self.assertFalse(Submission.objects.exists())
        self.assertEqual(self.edit(self.catalog("validation")[0], {"a1Approved": 2600}).status_code, 200)
        self.assertEqual(workflow.queue_items(self.request(), "validation"), [])
        self.include(self.first, "validation")
        self.assertEqual(len(workflow.queue_items(self.request(), "validation")), 1)
        self.assertEqual(len(self.catalog("validation")), 2)
        self.first.refresh_from_db()
        self.assertEqual(views.item_revision(self.first), original_revision)
        self.assertEqual(self.first.payload["priceInfo"]["a1Approved"], 2500)
        self.assertFalse(Notice.objects.exists())

    def test_direct_validation_can_advance_and_direct_approval_can_publish(self):
        self.assertEqual(self.edit_and_include(self.catalog("validation")[0], {"a1Approved": 2600}).status_code, 200)
        self.advance()
        self.assertEqual(self.pending()[0]["after"]["a1Approved"], "2600.00")
        self.assertEqual(self.edit_and_include(self.catalog("approval")[1], {"a1Approved": 2700}).status_code, 200)
        self.assertEqual(self.publish().status_code, 200)
        self.first.refresh_from_db()
        self.second.refresh_from_db()
        self.assertEqual(self.first.payload["priceInfo"]["a1Approved"], "2600.00")
        self.assertEqual(self.second.payload["priceInfo"]["a1Approved"], "2700.00")
        self.assertFalse(Submission.objects.exists())
        self.assertFalse(any(item["changedKeys"] for item in self.catalog("approval")))

    def test_stage_drafts_are_independent_and_publication_retains_unsubmitted_changes(self):
        self.save_and_include(self.first, a1Approved=2800)
        self.assertEqual(self.edit_and_include(self.catalog("validation")[0], {"a1Approved": 2600}).status_code, 200)
        self.assertEqual(self.edit_and_include(self.catalog("approval")[0], {"bomPrice": 1100}).status_code, 200)
        self.assertEqual(Submission.objects.filter(product=self.first).count(), 2)
        self.assertEqual(self.catalog("validation")[0]["after"]["a1Approved"], "2600.00")
        self.assertEqual(self.catalog("approval")[0]["after"]["a1Approved"], 2500)
        self.assertEqual(self.publish().status_code, 200)
        self.assertEqual(Draft.objects.get(product=self.first).price_info, {"a1Approved": "2800.00"})
        validation = self.catalog("validation")[0]
        self.assertTrue(validation["sourceChanged"])
        self.assertEqual(self.edit_and_include(validation, {"a1Approved": 2650}).status_code, 409)
        self.assertEqual(self.edit_and_include(validation, {"a1Approved": 2650}, confirmSourceChange=True).status_code, 200)

    def test_same_stage_creation_and_handoff_reject_stale_editors(self):
        first = self.catalog("approval")[0]
        self.assertEqual(self.edit_and_include(first, {"a1Approved": 2700}).status_code, 200)
        self.assertEqual(self.edit_and_include(first, {"a1Approved": 2800}).status_code, 409)
        old = self.catalog("approval")[0]
        self.edit_and_include(self.catalog("validation")[0], {"a1Approved": 2600})
        items = workflow.queue_items(self.request(), "validation")
        response = workflow.price_workflow_advance(self.request("post", {"items": [{key: item[key] for key in ("productId", "revision", "productRevision")} for item in items]}))
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.pending()[0]["after"]["a1Approved"], "2700.00")
        self.assertEqual(self.edit_and_include(self.catalog("approval")[0], {"a1Approved": 2500}).status_code, 200)
        self.advance()
        self.assertEqual(self.edit_and_include(old, {"a1Approved": 2750}).status_code, 409)
        self.assertEqual(Submission.objects.filter(product=self.first).count(), 1)
        self.assertEqual(self.pending()[0]["after"]["a1Approved"], "2600.00")

    def test_direct_edit_respects_stage_domain_fields_and_effective_proxy_identity(self):
        row = self.catalog("approval", user="EDITOR")[0]
        self.assertFalse(row["canEdit"])
        self.assertEqual(self.edit_and_include(row, {"a1Approved": 2700}, user="EDITOR").status_code, 403)
        Settings.objects.create(pk=1, owners={"approval": [{"id": "EDITOR"}]})
        self.assertTrue(self.catalog("approval", user="EDITOR")[0]["canEdit"])
        self.assertEqual(self.catalog("approval", user="OUTSIDER"), [])
        self.editor.field_permissions["priceInfo.a1Approved"] = "hidden"
        self.editor.save()
        row = self.catalog("approval", user="EDITOR")[0]
        self.assertNotIn("a1Approved", row["before"])
        self.assertEqual(self.edit_and_include(row, {"a1Approved": 2700}, user="EDITOR").status_code, 403)
        other = self.product("其他域产品", product_domain="合作设备")
        self.assertEqual(self.catalog("approval", user="EDITOR", products=[other]), [])
        self.assertEqual(self.edit_and_include({**row, "productId": other.pk, "productRevision": views.item_revision(other)}, {"bomPrice": 1100}, user="EDITOR").status_code, 403)
        proxy = self.request(user="OUTSIDER")
        proxy.auth_is_proxy, proxy.auth_actor_user_id = True, "EDITOR"
        self.assertFalse(workflow.can_operate(proxy, "approval"))

    def test_direct_save_is_atomic_and_reset_does_not_create_empty_release(self):
        row = self.catalog("approval")[0]
        for bad in ({"a1Approved": True}, {"a1Approved": 1.001}, {"a0Auto": 123}):
            self.assertEqual(self.edit_and_include(row, bad).status_code, 400)
        with patch.object(views, "record_archive_mutation", side_effect=RuntimeError("audit failed")), self.assertRaises(RuntimeError):
            self.edit_and_include(row, {"a1Approved": 2600})
        self.assertFalse(Submission.objects.exists())
        self.edit_and_include(row, {"a1Approved": 2600})
        self.edit_and_include(self.catalog("approval")[0], {"a1Approved": 2500})
        self.assertTrue(self.pending()[0]["pending"])
        response = self.publish()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.content)["publishedCount"], 0)
        self.assertFalse(Notice.objects.exists())
        self.assertFalse(Submission.objects.exists())

    def test_catalog_does_not_leak_deleted_products_and_rejects_invalid_id_lists(self):
        from django.utils import timezone
        self.first.deleted_at = timezone.now()
        self.first.save()
        self.assertEqual([row["productId"] for row in self.catalog("validation")], [self.second.pk])
        for ids in ("", "invalid", "-1", ",".join(["1"] * 101)):
            response = workflow.price_workflow_queue(self.request(data={"stage": "approval", "productIds": ids}))
            self.assertEqual(response.status_code, 400)

    def test_direct_stage_work_keeps_batched_notifications_at_explicit_handoffs(self):
        Settings.objects.create(pk=1, owners={"approval": [{"id": "EDITOR"}]}, release_recipients=[{"id": "EDITOR"}])
        for row in self.catalog("validation"):
            self.edit_and_include(row, {"a1Approved": 2600})
        self.assertFalse(Notice.objects.exists())
        self.advance()
        self.assertEqual(Notice.objects.filter(stage="approval").count(), 1)
        self.assertEqual(self.publish().status_code, 200)
        self.assertEqual(Notice.objects.filter(stage="release").count(), 1)

    def test_upstream_filter_tracks_handoffs_not_edits_and_confirmation_merges_sources(self):
        self.save_and_include(self.first, a1Approved=2600)
        self.submit(advance=False)
        self.edit_and_include(self.catalog("validation")[1], {"a1Approved": 2700})
        upstream = workflow.queue_items(self.request(), "validation", source="upstream")
        self.assertEqual([item["productId"] for item in upstream], [self.first.pk])
        self.edit_and_include(upstream[0], {"a1Approved": 2650})
        self.assertEqual(workflow.queue_items(self.request(), "validation", source="upstream")[0]["after"]["a1Approved"], "2650.00")
        self.assertEqual(self.catalog("validation")[1]["source"], "direct")
        self.assertEqual(len(workflow.queue_items(self.request(), "validation")), 2)
        self.advance()
        self.assertEqual(len(workflow.queue_items(self.request(), "approval", source="upstream")), 2)
        third = self.product("审核直接修改")
        self.edit_and_include(self.catalog("approval", products=[third])[0], {"a1Approved": 2800})
        self.assertEqual(len(workflow.queue_items(self.request(), "approval", source="upstream")), 2)
        self.assertEqual(len(self.pending()), 3)
        response = self.publish()
        self.assertEqual(json.loads(response.content)["publishedCount"], 3)
        self.assertEqual(workflow.queue_items(self.request(), "approval", source="upstream"), [])

    def test_source_filter_respects_domains_and_ids_and_rejects_unknown_values(self):
        other = self.product("其他域", product_domain="合作设备")
        for product in (self.first, other):
            self.save_and_include(product, a1Approved=2600)
            self.submit(domain=product.product_domain, advance=False)
        self.assertEqual(len(workflow.queue_items(self.request(), "validation", source="upstream")), 2)
        response = workflow.price_workflow_queue(self.request(data={"stage": "validation", "source": "upstream"}, user="EDITOR"))
        self.assertEqual([row["productId"] for row in json.loads(response.content)["items"]], [self.first.pk])
        response = workflow.price_workflow_queue(self.request(data={"stage": "validation", "source": "upstream", "productIds": str(self.second.pk)}))
        self.assertEqual(json.loads(response.content)["items"], [])
        response = workflow.price_workflow_queue(self.request(data={"stage": "validation", "source": "anything"}))
        self.assertEqual(response.status_code, 400)

    def test_handoff_conflict_preserves_entire_batch_and_sends_no_notification(self):
        Settings.objects.create(pk=1, owners={"approval": [{"id": "EDITOR"}]})
        for item in self.catalog("validation"):
            self.edit_and_include(item, {"a1Approved": 2600})
        self.edit_and_include(self.catalog("approval")[1], {"a1Approved": 2700})
        before = list(Submission.objects.order_by("pk").values())
        items = workflow.queue_items(self.request(), "validation")
        response = workflow.price_workflow_advance(self.request("post", {"items": [{key: item[key] for key in ("productId", "revision", "productRevision")} for item in items]}))
        self.assertEqual(response.status_code, 409)
        self.assertEqual(list(Submission.objects.order_by("pk").values()), before)
        self.assertFalse(Notice.objects.exists())
        # Equal values are safe to hand off without losing saved work.
        self.edit_and_include(self.catalog("validation")[1], {"a1Approved": 2700})
        self.advance()
        self.assertEqual(Notice.objects.filter(stage="approval").count(), 1)

    def test_upstream_resubmission_protects_edits_in_both_receiving_stages(self):
        for stage in ("validation", "approval"):
            with self.subTest(stage=stage):
                self.save_and_include(self.first, a1Approved=2600)
                self.submit(advance=stage == "approval")
                self.edit_and_include(self.catalog(stage)[0], {"a1Approved": 2700})
                self.save_and_include(self.first, a1Approved=2800)
                payload = self.submission_payload()
                before = list(Submission.objects.values())
                response = price_submissions.price_submission_list(self.request("post", payload))
                self.assertEqual(response.status_code, 409)
                self.assertEqual(list(Submission.objects.values()), before)
                self.edit_and_include(self.catalog(stage)[0], {"a1Approved": 2500})
                self.submit(advance=False)
                self.assertEqual(self.catalog("validation")[0]["after"]["a1Approved"], "2800.00")
                Submission.objects.all().delete()
