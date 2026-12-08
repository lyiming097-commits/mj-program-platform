import json
from unittest.mock import patch

from django.test import Client, TestCase
from django.utils import timezone

from . import price_modifications as api, views
from .models import (
    ProductArchiveBomPriceChange, ProductArchiveCategoryTree,
    ProductArchiveFieldPermissionGroup, ProductArchiveHistory, ProductArchivePriceRelease,
    ProductArchivePriceModification, ProductArchiveProduct,
)
from .test_support import AdminRequestFactory, set_business_identity


class PriceModificationTests(TestCase):
    def setUp(self):
        self.factory = AdminRequestFactory()
        ProductArchiveCategoryTree.objects.create(key="default", items=[
            {"id": "A", "name": "自制设备", "children": []},
            {"id": "B", "name": "合作设备", "children": []},
        ])
        self.product = ProductArchiveProduct.objects.create(name="草稿价格产品", product_domain="自制设备", payload={
            "priceInfo": {"bomPrice": 1000, "a1Approved": 2500, "a0Factor": 0.5, "a1Factor": 0.8},
            "unrelated": "保留",
        })
        self.editor = ProductArchiveFieldPermissionGroup.objects.create(name="价格编辑", scopes={
            "employees": [{"id": "EDITOR"}], "managedDomains": [{"id": "A", "name": "自制设备"}],
        }, field_permissions={f"priceInfo.{key}": "edit" for key in api.PRICE_KEYS})

    def call(self, *, action=None, prices=None, user="EDITOR", payload_override=None):
        self.product.refresh_from_db()
        draft = ProductArchivePriceModification.objects.filter(product=self.product).first()
        payload = {"revision": views.item_revision(draft) if draft else "", "productRevision": views.item_revision(self.product)}
        if prices is not None:
            payload["priceInfo"] = prices
        else:
            payload["action"] = action
        payload.update(payload_override or {})
        request = (self.factory.patch if prices is not None else self.factory.post)(
            f"/api/product-archive/products/{self.product.pk}/price-modification/", data=json.dumps(payload), content_type="application/json")
        if user != "ADMIN":
            set_business_identity(request, user)
        response = api.price_modification_detail(request, self.product.pk)
        return response.status_code, json.loads(response.content)

    def save(self, **prices):
        status, payload = self.call(prices=prices)
        self.assertEqual(status, 200, payload)
        return payload

    def test_save_keeps_formal_prices_and_legacy_actions_cannot_bypass_review(self):
        revision = views.item_revision(self.product)
        self.save(a1Approved=2600, bomPrice=1100)
        for action in ("submit", "withdraw", "publish"):
            for user in ("EDITOR", "ADMIN"):
                self.assertEqual(self.call(action=action, user=user)[0], 409)
        self.product.refresh_from_db()
        self.assertEqual(views.item_revision(self.product), revision)
        self.assertEqual(self.product.payload["priceInfo"]["a1Approved"], 2500)
        self.assertFalse(ProductArchiveBomPriceChange.objects.exists())
        self.assertEqual(self.call(action="discard")[0], 200)
        self.assertFalse(ProductArchivePriceModification.objects.exists())

    def test_stale_draft_or_product_revision_cannot_overwrite_and_conflict_keeps_draft(self):
        first = self.save(a1Approved=2600)["modification"]["revision"]
        self.save(a1Approved=2700)
        self.assertEqual(self.call(prices={"a1Approved": 2800}, payload_override={"revision": first})[0], 409)
        self.product.payload["priceInfo"]["a1Approved"] = 2900
        self.product.save()
        self.assertEqual(self.call(action="publish", user="ADMIN")[0], 409)
        self.assertEqual(ProductArchivePriceModification.objects.get().status, "draft")
        self.assertEqual(self.call(prices={"a1Approved": 2800})[0], 409)
        self.assertEqual(self.call(action="discard")[0], 200)
        self.save(a1Approved=3000)

    def test_hidden_readonly_fields_are_not_readable_or_writable_in_drafts(self):
        self.save(a1Approved=2600, bomPrice=1200)
        self.editor.field_permissions = {"priceInfo.a1Approved": "edit", "priceInfo.bomPrice": "hidden"}
        self.editor.save()
        request = set_business_identity(self.factory.get("/", {"productIds": self.product.pk}), "EDITOR")
        response = api.price_modification_list(request)
        item = json.loads(response.content)["items"][0]
        self.assertNotIn("bomPrice", item["priceInfo"])
        self.assertFalse(item["canSubmit"])
        self.assertEqual(self.call(prices={"bomPrice": 1300})[0], 403)
        self.assertEqual(self.call(action="discard")[0], 403)
        self.editor.field_permissions = {"priceInfo.a1Approved": "readonly"}
        self.editor.save()
        self.assertEqual(self.call(prices={"a1Approved": 2700})[0], 403)

    def test_non_price_edits_and_equivalent_numbers_do_not_invalidate_drafts(self):
        self.save(a1Approved=2600)
        base = api.price_revision(self.product)
        self.product.name = "更新产品资料"
        self.product.payload.update(unrelated="更新", parameters=[{"name": "新参数"}])
        self.product.payload["priceInfo"].update(bomPrice="1000.00", a0Factor="0.50", costDescription="新说明", bomLink="https://example.com/bom", a0Auto=999)
        self.product.save()
        self.assertEqual(api.price_revision(self.product), base)
        draft = ProductArchivePriceModification.objects.get()
        item = api.modification_payload(set_business_identity(self.factory.get("/"), "EDITOR"), self.product, draft)
        self.assertFalse(item["sourceChanged"])
        self.assertTrue(item["canEdit"])
        self.save(a1Approved=2700)
        self.assertEqual(ProductArchivePriceModification.objects.get().base_revision, base)

    def test_legacy_drafts_upgrade_if_unchanged_and_require_explicit_recheck_if_stale(self):
        self.save(a1Approved=2600, bomPrice=1100)
        ProductArchivePriceModification.objects.update(base_revision=views.item_revision(self.product))
        self.save(a1Approved=2700)
        self.assertEqual(ProductArchivePriceModification.objects.get().base_revision, api.price_revision(self.product))
        ProductArchivePriceModification.objects.update(base_revision=views.item_revision(self.product))
        self.product.name = "旧草稿之后更新资料"
        self.product.save()
        item = api.modification_payload(set_business_identity(self.factory.get("/"), "EDITOR"), self.product, ProductArchivePriceModification.objects.get())
        self.assertTrue(item["sourceChanged"])
        self.assertTrue(item["canEdit"])
        unchanged_revision = views.item_revision(self.product)
        for override in ({}, {"confirmSourceChange": False}, {"confirmSourceChange": True}):
            # An explicit review must include every saved difference.
            self.assertEqual(self.call(prices={"a1Approved": 2700}, payload_override=override)[0], 409)
        status, response = self.call(prices={"a1Approved": 2700, "bomPrice": 1100}, payload_override={"confirmSourceChange": True})
        self.assertEqual(status, 200, response)
        self.assertFalse(response["modification"]["sourceChanged"])
        self.assertEqual(ProductArchivePriceModification.objects.get().price_info, {"a1Approved": "2700.00", "bomPrice": "1100.00"})
        self.product.refresh_from_db()
        self.assertEqual(views.item_revision(self.product), unchanged_revision)
        self.assertEqual(self.product.payload["priceInfo"]["a1Approved"], 2500)
        self.assertFalse(ProductArchivePriceRelease.objects.exists())
        self.assertFalse(ProductArchiveBomPriceChange.objects.exists())
        self.assertTrue(ProductArchiveHistory.objects.filter(action="重新核对价格草稿").exists())

    def test_recheck_requires_all_field_permissions_and_exact_current_revisions(self):
        self.save(a1Approved=2700, bomPrice=1100)
        draft_revision = views.item_revision(ProductArchivePriceModification.objects.get())
        product_revision = views.item_revision(self.product)
        self.product.payload["priceInfo"]["bomPrice"] = 1050
        self.product.save()
        prices = {"a1Approved": 2700, "bomPrice": 1100}
        confirm = {"confirmSourceChange": True}
        for override in ({**confirm, "revision": "old"}, {**confirm, "productRevision": product_revision}):
            self.assertEqual(self.call(prices=prices, payload_override=override)[0], 409)
        for invalid in ("true", 1, None):
            self.assertEqual(self.call(prices=prices, payload_override={"confirmSourceChange": invalid})[0], 400)
        for access in ("readonly", "hidden"):
            self.editor.field_permissions["priceInfo.bomPrice"] = access
            self.editor.save()
            item = api.modification_payload(set_business_identity(self.factory.get("/"), "EDITOR"), self.product, ProductArchivePriceModification.objects.get())
            self.assertFalse(item["canEdit"])
            self.assertEqual(self.call(prices={"a1Approved": 2700}, payload_override=confirm)[0], 403)
        self.assertEqual(views.item_revision(ProductArchivePriceModification.objects.get()), draft_revision)
        self.editor.field_permissions["priceInfo.bomPrice"] = "edit"
        self.editor.save()
        self.assertEqual(self.call(prices=prices, payload_override=confirm)[0], 200)
        self.assertEqual(self.call(prices=prices, payload_override={**confirm, "revision": draft_revision})[0], 409)

    def test_recheck_and_audit_roll_back_together(self):
        self.save(a1Approved=2700)
        self.product.payload["priceInfo"]["a1Approved"] = 2600
        self.product.save()
        before = ProductArchivePriceModification.objects.get()
        with patch.object(views, "record_archive_mutation", side_effect=RuntimeError("audit failed")):
            with self.assertRaises(RuntimeError):
                self.call(prices={"a1Approved": 2800}, payload_override={"confirmSourceChange": True})
        after = ProductArchivePriceModification.objects.get()
        self.assertEqual(after.price_info, before.price_info)
        self.assertEqual(after.base_revision, before.base_revision)
        self.assertEqual(views.item_revision(after), views.item_revision(before))

    def test_scope_and_deleted_products_are_enforced(self):
        self.assertEqual(self.call(prices={"a1Approved": 2600}, user="OUTSIDER")[0], 403)
        self.product.product_domain = "合作设备"
        self.product.save()
        self.assertEqual(self.call(prices={"a1Approved": 2600})[0], 403)
        self.product.deleted_at = timezone.now()
        self.product.save()
        self.assertEqual(self.call(prices={"a1Approved": 2600}, user="ADMIN")[0], 404)

    def test_derived_arbitrary_and_invalid_values_are_rejected_atomically(self):
        for prices in ({"a0Auto": 1}, {"a1Approved": True}, {"a1Approved": "NaN"}, {"a1Approved": "1.001"}, {"a1Approved": 2600, "name": "不许改"}):
            with self.subTest(prices=prices):
                self.assertEqual(self.call(prices=prices)[0], 400)
        self.assertFalse(ProductArchivePriceModification.objects.exists())
        self.assertEqual(self.call(prices={"a1Approved": 2600}, payload_override={"productRevision": "old"})[0], 409)

    def test_native_routes_require_login(self):
        client = Client()
        self.assertEqual(client.get("/api/product-archive/price-modifications/?productIds=1").status_code, 401)
        self.assertEqual(client.post(f"/api/product-archive/products/{self.product.pk}/price-modification/", data="{}", content_type="application/json").status_code, 401)

    def test_save_and_audit_are_one_transaction(self):
        self.save(a1Approved=2700)
        with patch.object(views, "record_archive_mutation", side_effect=RuntimeError("audit failed")):
            with self.assertRaises(RuntimeError):
                self.call(prices={"a1Approved": 2800})
        self.assertEqual(ProductArchivePriceModification.objects.get().price_info, {"a1Approved": "2700.00"})
