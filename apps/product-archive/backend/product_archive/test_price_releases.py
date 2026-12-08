import json
import importlib
from types import SimpleNamespace

from django.apps import apps
from unittest.mock import patch

from django.test import Client, TestCase
from django.utils import timezone

from . import price_modifications, price_releases as api, price_submissions as submissions, price_workflow as workflow, views
from .models import (
    ProductArchiveBomPriceChange, ProductArchiveCategoryTree, ProductArchiveHistory,
    ProductArchiveFieldPermissionGroup, ProductArchivePriceModification,
    ProductArchivePriceRelease, ProductArchivePriceSubmission, ProductArchiveProduct,
)
from .test_support import AdminRequestFactory, set_business_identity


class PriceReleaseFixture:
    domain = "自制设备"

    def setUp(self):
        self.factory = AdminRequestFactory()
        ProductArchiveCategoryTree.objects.create(key="default", items=[
            {"id": "A", "name": self.domain, "children": []},
            {"id": "B", "name": "合作设备", "children": []},
        ])
        self.editor = ProductArchiveFieldPermissionGroup.objects.create(name="价格编辑", scopes={
            "employees": [{"id": "EDITOR"}], "managedDomains": [{"id": "A", "name": self.domain}],
        }, field_permissions={f"priceInfo.{key}": "edit" for key in price_modifications.PRICE_KEYS})
        self.first, self.second = self.product("产品一"), self.product("产品二")

    def product(self, name, **kwargs):
        return ProductArchiveProduct.objects.create(name=name, model="MODEL", product_domain=kwargs.pop("product_domain", self.domain),
            payload={"priceInfo": {"bomPrice": 1000, "a1Approved": 2500, "a0Auto": 999}, "unrelated": "保留"}, **kwargs)

    def request(self, method="get", data=None, user="ADMIN"):
        req = self.factory.get("/", data or {"productDomain": self.domain}) if method == "get" else self.factory.post("/", json.dumps(data), content_type="application/json")
        if user != "ADMIN":
            set_business_identity(req, user)
        return req

    def save(self, product, user="ADMIN", **prices):
        product.refresh_from_db()
        draft = ProductArchivePriceModification.objects.filter(product=product).first()
        payload = {"revision": views.item_revision(draft) if draft else "", "productRevision": views.item_revision(product), "priceInfo": prices}
        req = self.factory.patch("/", json.dumps(payload), content_type="application/json")
        if user != "ADMIN":
            set_business_identity(req, user)
        response = price_modifications.price_modification_detail(req, product.pk)
        self.assertEqual(response.status_code, 200, response.content)

    def selection(self, product, stage="modification", action="include", user="ADMIN", **extra):
        from .price_review_selection import price_review_submit
        product.refresh_from_db()
        query = ProductArchivePriceModification.objects.filter(product=product) if stage == "modification" else ProductArchivePriceSubmission.objects.filter(product=product, stage=stage)
        row = query.first()
        payload = {"stage": stage, "action": action, "revision": views.item_revision(row) if row else "", "productRevision": views.item_revision(product), **extra}
        return price_review_submit(self.request("post", payload, user=user), product.pk)

    def include(self, product, stage="modification", user="ADMIN"):
        response = self.selection(product, stage, user=user)
        self.assertEqual(response.status_code, 200, response.content)

    def save_and_include(self, product, user="ADMIN", **prices):
        self.save(product, user=user, **prices)
        self.include(product, user=user)

    def submission_payload(self, domain=None, user="ADMIN"):
        domain = domain or self.domain
        response = submissions.price_submission_list(self.request(data={"productDomain": domain}, user=user))
        self.assertEqual(response.status_code, 200, response.content)
        return {"productDomain": domain, "items": [{key: item[key] for key in ("productId", "revision", "productRevision", "submissionRevision")} for item in json.loads(response.content)["items"]]}

    def submit(self, domain=None, user="ADMIN", payload=None, advance=True):
        response = submissions.price_submission_list(self.request("post", payload or self.submission_payload(domain, user), user=user))
        self.assertEqual(response.status_code, 200, response.content)
        if advance:
            self.advance()
        return json.loads(response.content)

    def advance(self):
        items = workflow.queue_items(self.request(), "validation")
        if items:
            response = workflow.price_workflow_advance(self.request("post", {"items": [{key: item[key] for key in ("productId", "revision", "productRevision")} for item in items]}))
            self.assertEqual(response.status_code, 200, response.content)

    def pending(self):
        response = api.price_release_pending(self.request())
        self.assertEqual(response.status_code, 200, response.content)
        return json.loads(response.content)["items"]

    def confirmation(self):
        return {"items": [{**{key: item[key] for key in ("productId", "revision", "productRevision")}, "priceInfo": {}} for item in self.pending()]}

    def publish(self, payload=None):
        return api.price_release_list(self.request("post", self.confirmation() if payload is None else payload))


class PriceReleaseTests(PriceReleaseFixture, TestCase):
    def test_legacy_queue_publication_preserves_source_amount_in_bom_and_never_reintroduces_key(self):
        product = self.product("旧导入设备", product_domain="合作设备")
        product.payload["priceInfo"].update(bomPrice="", a0Base="18250.00", a0Factor=0.6, a1Factor=0.93)
        product.save()
        self.save_and_include(product, a1Approved=2600)
        self.submit("合作设备")
        response = self.publish()
        self.assertEqual(response.status_code, 200, response.content)
        product.refresh_from_db()
        self.assertNotIn("a0Base", product.payload["priceInfo"])
        self.assertEqual(product.payload["priceInfo"]["bomPrice"], "18250.00")
        self.assertEqual(product.payload["priceInfo"]["a0Factor"], 1)
        self.assertEqual(views.product_to_dict(product)["priceInfo"]["a0Auto"], 18250)
        for side in ("before", "after"):
            prices = ProductArchivePriceRelease.objects.get().products[0][side]
            self.assertNotIn("a0Base", prices)
            self.assertEqual(prices["bomPrice"], "18250.00")

    def test_save_and_submit_never_change_formal_prices_and_only_submissions_enter_review(self):
        revision = views.item_revision(self.first)
        self.save_and_include(self.first, user="EDITOR", a1Approved=2600, bomPrice=1100)
        self.save_and_include(self.second, a1Approved=2400)
        self.assertEqual(self.pending(), [])
        self.submit(user="EDITOR")
        self.first.refresh_from_db()
        self.assertEqual(views.item_revision(self.first), revision)
        self.assertEqual(self.first.payload["priceInfo"]["a1Approved"], 2500)
        self.assertFalse(ProductArchivePriceRelease.objects.exists())
        self.assertFalse(ProductArchiveBomPriceChange.objects.exists())
        self.assertEqual(len(self.pending()), 2)
        self.assertEqual(self.submission_payload()["items"], [])
        self.save_and_include(self.first, a1Approved=2800)
        self.assertEqual(self.pending()[0]["after"]["a1Approved"], "2600.00")
        self.submit()
        self.assertEqual(len(self.pending()), 2)
        self.assertEqual(self.pending()[0]["after"]["a1Approved"], "2800.00")
        self.assertEqual(ProductArchivePriceSubmission.objects.count(), 2)

    def test_review_edits_publish_batch_with_immutable_excel_snapshots_and_audit(self):
        self.first.short_name, self.first.level_two, self.first.category = "产品一简称", "讲台", "智能讲台"
        self.first.payload["priceInfo"].update(bomLink="https://example.com/bom", costDescription="成本说明")
        self.first.save()
        self.save_and_include(self.first, a1Approved=2600, bomPrice=1100)
        self.save_and_include(self.second, a1Approved=2400)
        self.submit()
        payload = self.confirmation()
        payload["items"][0]["priceInfo"] = {"a1Approved": 2650}
        response = self.publish(payload)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(json.loads(response.content)["publishedCount"], 2)
        release = ProductArchivePriceRelease.objects.get()
        self.first.refresh_from_db()
        self.assertEqual(self.first.payload["priceInfo"]["a1Approved"], "2650.00")
        self.assertEqual(self.first.payload["unrelated"], "保留")
        self.assertNotIn("a0Auto", self.first.payload["priceInfo"])
        self.assertEqual(set(ProductArchivePriceModification.objects.values_list("status", flat=True)), {"published"})
        self.assertEqual(ProductArchiveBomPriceChange.objects.count(), 1)
        self.assertEqual(self.pending(), [])
        self.assertEqual(release.products[0]["before"]["a1Approved"], 2500)
        self.assertEqual(release.products[0]["after"]["a1Approved"], "2650.00")
        self.assertEqual(release.products[0]["shortName"], "产品一简称")
        self.assertEqual(release.products[0]["before"]["bomLink"], "https://example.com/bom")
        self.assertTrue(ProductArchiveHistory.objects.filter(action="发版核验发布").exists())

    def test_pending_merges_all_domains_and_pages_but_excludes_unsent_empty_deleted(self):
        for index in range(21):
            self.save_and_include(self.product(f"跨页产品{index}"), a1Approved=2600)
        other = self.product("其他域", product_domain="合作设备")
        self.save_and_include(other, a1Approved=2700)
        deleted = self.product("已删除")
        self.save_and_include(deleted, a1Approved=2800)
        self.submit()
        self.submit("合作设备")
        deleted.deleted_at = timezone.now()
        deleted.save()
        self.save(self.first, a1Approved=2900)  # Not submitted.
        self.save(self.second, a1Approved=2500)  # No difference.
        self.assertEqual(len(self.pending()), 22)
        self.assertEqual(self.publish().status_code, 200)
        other.refresh_from_db()
        self.assertEqual(other.payload["priceInfo"]["a1Approved"], "2700.00")
        self.assertEqual(ProductArchivePriceRelease.objects.count(), 2)
        self.assertEqual(sum(len(row.products) for row in ProductArchivePriceRelease.objects.all()), 22)
        self.first.refresh_from_db()
        self.assertEqual(self.first.payload["priceInfo"]["a1Approved"], 2500)

    def test_review_does_not_consume_unsubmitted_followup_changes_or_undo_reviewer_edits(self):
        self.save_and_include(self.first, a1Approved=2600, bomPrice=1100)
        self.submit()
        self.save(self.first, a1Approved=2700)  # BOM unchanged since submission.
        payload = self.confirmation()
        payload["items"][0]["priceInfo"] = {"bomPrice": 1200}
        self.assertEqual(self.publish(payload).status_code, 200)
        draft = ProductArchivePriceModification.objects.get(product=self.first)
        self.first.refresh_from_db()
        self.assertEqual(draft.price_info, {"a1Approved": "2700.00"})
        self.assertEqual(draft.base_revision, price_modifications.price_revision(self.first))
        self.assertEqual(self.first.payload["priceInfo"]["a1Approved"], "2600.00")
        self.assertEqual(self.first.payload["priceInfo"]["bomPrice"], "1200.00")
        self.assertEqual(self.pending(), [])
        self.include(self.first)
        self.submit()
        self.assertEqual(self.publish().status_code, 200)
        self.first.refresh_from_db()
        self.assertEqual(self.first.payload["priceInfo"]["bomPrice"], "1200.00")

    def test_reset_submission_still_flows_and_review_can_remove_all_differences(self):
        self.save_and_include(self.first, a1Approved=2600)
        self.submit()
        self.save_and_include(self.first, a1Approved=2500)
        candidates = submissions.price_submission_list(self.request())
        self.assertEqual(json.loads(candidates.content)["items"][0]["changedKeys"], [])
        self.submit()
        self.assertEqual(len(self.pending()), 1)
        self.assertEqual(self.publish().status_code, 200)
        self.save_and_include(self.first, a1Approved=2600)
        self.submit()
        payload = self.confirmation()
        payload["items"][0]["priceInfo"] = {"a1Approved": 2500}
        self.assertEqual(self.publish(payload).status_code, 200)
        self.assertEqual(self.pending(), [])
        self.assertFalse(ProductArchivePriceRelease.objects.exists())
        self.first.refresh_from_db()
        self.assertEqual(self.first.payload["priceInfo"]["a1Approved"], 2500)

    def test_stale_review_or_changed_queue_never_partially_publishes(self):
        self.save_and_include(self.first, a1Approved=2600)
        self.save_and_include(self.second, a1Approved=2700)
        self.submit()
        for conflict in ("submission", "set", "product", "source"):
            payload = self.confirmation()
            if conflict == "submission":
                self.save_and_include(self.second, a1Approved=2800)
                self.submit()
            elif conflict == "set":
                payload["items"].pop()
            elif conflict == "product":
                payload["items"][-1]["productRevision"] = "old"
            else:
                self.second.payload["priceInfo"]["bomPrice"] = 1050
                self.second.save()
            self.assertEqual(self.publish(payload).status_code, 409)
            self.assertFalse(ProductArchivePriceRelease.objects.exists())
            self.first.refresh_from_db()
            self.assertEqual(self.first.payload["priceInfo"]["a1Approved"], 2500)
            self.assertEqual(ProductArchivePriceSubmission.objects.count(), 2)
        # Changed formal prices require explicit row recheck before publication.
        self.assertTrue(self.pending()[-1]["sourceChanged"])
        self.assertEqual(self.publish().status_code, 409)
        item = self.pending()[-1]
        response = workflow.price_workflow_queue_detail(self.factory.patch("/", json.dumps({
            "stage": "approval", "revision": item["revision"], "productRevision": item["productRevision"],
            "priceInfo": {key: item["after"][key] for key in item["changedKeys"]}, "confirmSourceChange": True,
        }), content_type="application/json"), item["productId"])
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.publish().status_code, 200)

    def test_submission_checks_entire_candidate_set_and_all_three_revisions(self):
        self.save_and_include(self.first, a1Approved=2600)
        for key in ("revision", "productRevision", "submissionRevision"):
            payload = self.submission_payload()
            payload["items"][0][key] = "old"
            response = submissions.price_submission_list(self.request("post", payload))
            self.assertEqual(response.status_code, 409)
            self.assertFalse(ProductArchivePriceSubmission.objects.exists())
        payload = self.submission_payload()
        self.save_and_include(self.second, a1Approved=2700)
        self.assertEqual(submissions.price_submission_list(self.request("post", payload)).status_code, 409)
        self.assertFalse(ProductArchivePriceSubmission.objects.exists())
        with patch.object(views, "record_archive_mutation", side_effect=RuntimeError("audit failed")):
            with self.assertRaises(RuntimeError):
                self.submit()
        self.assertFalse(ProductArchivePriceSubmission.objects.exists())

    def test_unrelated_catalog_edits_do_not_block_submission_or_warn_in_review(self):
        self.save_and_include(self.first, user="EDITOR", a1Approved=2600)
        stale_request = self.submission_payload(user="EDITOR")
        self.first.name = "更新名称"
        self.first.payload["priceInfo"]["costDescription"] = "更新成本说明"
        self.first.payload["parameters"] = [{"bid": "更新参数"}]
        self.first.save()
        # Even a non-price edit still invalidates an already-open request.
        self.assertEqual(submissions.price_submission_list(self.request("post", stale_request, user="EDITOR")).status_code, 409)
        self.submit(user="EDITOR")
        self.first.name = "再次更新名称"
        self.first.save()
        self.assertFalse(self.pending()[0]["sourceChanged"])
        self.assertEqual(self.publish().status_code, 200)
        self.first.refresh_from_db()
        self.assertEqual(self.first.name, "再次更新名称")
        self.assertEqual(self.first.payload["priceInfo"]["a1Approved"], "2600.00")

    def test_stale_legacy_draft_blocks_whole_submission_until_rechecked(self):
        self.save_and_include(self.first, user="EDITOR", a1Approved=2600)
        self.save_and_include(self.second, user="EDITOR", bomPrice=1100)
        ProductArchivePriceModification.objects.filter(product=self.second).update(base_revision=views.item_revision(self.second))
        self.second.name = "旧草稿后更新名称"
        self.second.save()
        payload = self.submission_payload(user="EDITOR")
        self.assertEqual(submissions.price_submission_list(self.request("post", payload, user="EDITOR")).status_code, 409)
        self.assertFalse(ProductArchivePriceSubmission.objects.exists())
        draft = ProductArchivePriceModification.objects.get(product=self.second)
        request = set_business_identity(self.factory.patch("/", json.dumps({
            "revision": views.item_revision(draft), "productRevision": views.item_revision(self.second),
            "priceInfo": {"bomPrice": 1100}, "confirmSourceChange": True,
        }), content_type="application/json"), "EDITOR")
        self.assertEqual(price_modifications.price_modification_detail(request, self.second.pk).status_code, 200)
        self.assertEqual(submissions.price_submission_list(self.request("post", payload, user="EDITOR")).status_code, 409)
        self.submit(user="EDITOR")
        self.assertEqual(ProductArchivePriceSubmission.objects.count(), 2)

    def test_audit_failure_rolls_back_products_queue_drafts_bom_and_releases_across_domains(self):
        other = self.product("合作域", product_domain="合作设备")
        self.save_and_include(self.first, bomPrice=1200)
        self.save_and_include(other, bomPrice=1300)
        self.submit()
        self.submit("合作设备")
        with patch.object(views, "record_archive_mutation", side_effect=[None, RuntimeError("audit failed")]):
            with self.assertRaises(RuntimeError):
                self.publish()
        self.assertFalse(ProductArchivePriceRelease.objects.exists())
        self.assertFalse(ProductArchiveBomPriceChange.objects.exists())
        self.assertEqual(ProductArchivePriceSubmission.objects.count(), 2)
        for product in (self.first, other):
            product.refresh_from_db()
            self.assertEqual(product.payload["priceInfo"]["bomPrice"], 1000)
        self.assertEqual(set(ProductArchivePriceModification.objects.values_list("status", flat=True)), {"draft"})

    def test_versions_are_immutable_and_duplicate_confirmation_does_not_publish_twice(self):
        self.save_and_include(self.first, a1Approved=2600)
        self.submit()
        payload = self.confirmation()
        self.assertEqual(self.publish(payload).status_code, 200)
        self.assertEqual(self.publish(payload).status_code, 409)
        first = ProductArchivePriceRelease.objects.get()
        original_snapshot = first.products
        self.save_and_include(self.first, a1Approved=2700)
        self.submit()
        self.assertEqual(self.publish().status_code, 200)
        first.refresh_from_db()
        self.assertEqual(first.products, original_snapshot)
        self.first.delete()
        detail = json.loads(api.price_release_detail(self.request(), first.pk).content)["release"]
        self.assertEqual(detail["products"][0]["after"]["a1Approved"], "2600.00")
        self.assertEqual(json.loads(api.price_release_list(self.request()).content)["total"], 2)

    def test_editor_scope_field_permissions_proxy_target_and_history_visibility(self):
        self.save_and_include(self.first, a1Approved=2600, bomPrice=1200)
        self.editor.field_permissions["priceInfo.bomPrice"] = "hidden"
        self.editor.save()
        self.assertEqual(self.submission_payload(user="EDITOR")["items"], [])
        self.assertEqual(submissions.price_submission_list(self.request(data={"productDomain": "合作设备"}, user="EDITOR")).status_code, 403)
        self.assertEqual(submissions.price_submission_list(self.request(user="OUTSIDER")).status_code, 403)
        self.submit()
        payload = self.confirmation()
        self.assertEqual(api.price_release_pending(self.request(user="EDITOR")).status_code, 200)
        proxy = self.request("post", payload, user="EDITOR")
        proxy.auth_is_proxy, proxy.auth_actor_user_id = True, "PLATFORM-ADMIN"
        self.assertEqual(api.price_release_list(proxy).status_code, 403)
        ProductArchiveFieldPermissionGroup.objects.create(name="系统管理员", scopes={"employees": [{"id": "TARGET-ADMIN"}]}, field_permissions={})
        proxy = self.request("post", payload, user="TARGET-ADMIN")
        proxy.auth_is_proxy, proxy.auth_actor_user_id = True, "PLATFORM-ADMIN"
        self.assertEqual(api.price_release_list(proxy).status_code, 200)
        release = ProductArchivePriceRelease.objects.get()
        self.editor.field_permissions = {"name": "hidden", "model": "hidden", "priceInfo.bomPrice": "hidden", "priceInfo.a1Approved": "readonly"}
        self.editor.save()
        detail = json.loads(api.price_release_detail(self.request(user="EDITOR"), release.pk).content)["release"]["products"][0]
        self.assertEqual(detail["name"], "")
        self.assertEqual(detail["model"], "")
        self.assertNotIn("bomPrice", detail["after"])
        self.assertEqual(detail["changedKeys"], ["a1Approved"])
        self.assertEqual(api.price_release_detail(self.request(user="OUTSIDER"), release.pk).status_code, 403)

    def test_invalid_review_values_or_lost_permissions_cannot_mutate_batch(self):
        self.save_and_include(self.first, a1Approved=2600)
        self.submit()
        for prices in ({"a0Auto": 1}, {"a1Approved": True}, {"a1Approved": "NaN"}, {"a1Approved": "1.001"}):
            payload = self.confirmation()
            payload["items"][0]["priceInfo"] = prices
            self.assertEqual(self.publish(payload).status_code, 400)
            self.assertEqual(ProductArchivePriceSubmission.objects.count(), 1)
        with patch.object(api, "_can_edit_keys", return_value=False):
            self.assertEqual(self.publish().status_code, 403)
        self.assertFalse(ProductArchivePriceRelease.objects.exists())

    def test_routes_require_login_and_reject_malformed_requests(self):
        client = Client()
        for path in ("price-submissions/", "price-releases/", "price-releases/pending/", "price-releases/1/"):
            self.assertEqual(client.get(f"/api/product-archive/{path}").status_code, 401)
        for items in ([], [{}], [True], [{"productId": True, "revision": "", "productRevision": "", "priceInfo": {}}]):
            self.assertEqual(self.publish({"items": items}).status_code, 400)
        self.assertFalse(ProductArchivePriceRelease.objects.exists())

    def test_migration_moves_legacy_submissions_to_queue_and_unlocks_working_copy(self):
        self.save_and_include(self.first, a1Approved=2600)
        draft = ProductArchivePriceModification.objects.get(product=self.first)
        draft.status, draft.submitted_by = "submitted", "EDITOR"
        draft.save()
        revision = views.item_revision(draft)
        migration = importlib.import_module("product_archive.migrations.0075_price_submission")
        migration.copy_submitted(apps, SimpleNamespace(connection=SimpleNamespace(alias="default")))
        draft.refresh_from_db()
        queue = ProductArchivePriceSubmission.objects.get(product=self.first)
        self.assertEqual(draft.status, "draft")
        self.assertEqual(queue.draft_revision, revision)
        self.assertEqual(queue.price_info, draft.price_info)
        migration = importlib.import_module("product_archive.migrations.0076_price_workflow")
        migration.copy_draft_snapshot(apps, SimpleNamespace(connection=SimpleNamespace(alias="default")))
        selection_migration = importlib.import_module("product_archive.migrations.0084_price_review_selection")
        selection_migration.preserve_received_submissions(apps, SimpleNamespace(connection=SimpleNamespace(alias="default")))
        self.advance()
        self.save_and_include(self.first, a1Approved=2700)
        self.assertEqual(self.pending()[0]["after"]["a1Approved"], "2600.00")
