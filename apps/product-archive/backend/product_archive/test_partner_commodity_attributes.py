"""Domain-specific recommendations share the existing commodity API and ACL."""
import json
from unittest.mock import patch

from django.test import TestCase
from django.urls import resolve

from . import commodity_views
from .commodity_service import commodity_to_dict, commodity_summary_map, product_commodity_payload, product_commodity_payload_map
from .domains.commodity_storage import installed as commodity_storage_installed
from .domains.middleware import DomainCompatibilityMiddleware
from .models import ProductArchiveCommodity, ProductArchiveCommodityProduct, ProductArchiveProduct
from .test_support import AdminRequestFactory


class PartnerCommodityAttributeTests(TestCase):
    def setUp(self):
        self.factory = AdminRequestFactory()
        self.has_domain_storage = commodity_storage_installed()
        self.partner = ProductArchiveProduct.objects.create(name="合作设备", short_name="合作设备", product_domain="合作设备")
        self.standard = ProductArchiveProduct.objects.create(name="自制设备", short_name="自制设备", product_domain="自制设备")
        self.goods = ProductArchiveCommodity.objects.create(name="测试商品", short_name="测试商品", representative_product=self.partner)
        ProductArchiveCommodityProduct.objects.create(commodity=self.goods, product=self.partner, sort_order=1)
        self.options = ["主推", "次推", "备选", "待评估"]

    def request(self, method, payload, commodity_id=None):
        path = "/api/product-archive/commodities/"
        if commodity_id is not None:
            path += f"{commodity_id}/"
        request = getattr(self.factory, method)(path, data=json.dumps(payload), content_type="application/json")

        def endpoint(request):
            match = resolve(request.path)
            return match.func(request, *match.args, **match.kwargs)

        return DomainCompatibilityMiddleware(endpoint)(request)

    def update(self, changes, method="put"):
        self.goods.refresh_from_db()
        item = commodity_to_dict(self.goods)
        data = {key: item[key] for key in ("revision", "name", "shortName", "status")}
        data.update(changes)
        return self.request(method, data, self.goods.pk)

    def add_partner_alternative(self):
        alternative = ProductArchiveProduct.objects.create(name="其他合作设备", product_domain="合作设备")
        ProductArchiveCommodityProduct.objects.create(commodity=self.goods, product=alternative, sort_order=0)
        return alternative

    def test_legacy_normal_is_pending_in_every_projection_without_read_writes(self):
        before = self.goods.updated_at
        rows = [commodity_to_dict(self.goods), commodity_summary_map([self.partner])[self.partner.pk],
                product_commodity_payload(self.partner)["commodity"], product_commodity_payload_map([self.partner])[self.partner.pk]["commodity"]]
        for row in rows:
            self.assertEqual(row["commodityAttribute"], "待评估")
            self.assertEqual(row["commodityAttributeOptions"], self.options)
            self.assertEqual(row["commodityAttributeTextColor"], "#475569")
        self.goods.refresh_from_db()
        self.assertEqual(self.goods.commodity_attribute, "普通商品")
        self.assertEqual(self.goods.updated_at, before)

    def test_partner_saves_four_values_and_preserves_bindings_product_and_revision(self):
        product_before = ProductArchiveProduct.objects.values().get(pk=self.partner.pk)
        bindings_before = list(self.goods.product_bindings.values())
        previous_revision = commodity_to_dict(self.goods)["revision"]
        for value in self.options:
            response = self.update({"commodityAttribute": value})
            self.assertEqual(response.status_code, 200, response.content)
            item = json.loads(response.content)["item"]
            self.assertEqual(item["commodityAttribute"], value)
            self.assertNotEqual(item["revision"], previous_revision)
            previous_revision = item["revision"]
            self.assertEqual(commodity_summary_map([self.partner])[self.partner.pk]["commodityAttribute"], value)
        self.assertEqual(ProductArchiveProduct.objects.values().get(pk=self.partner.pk), product_before)
        self.assertEqual(list(self.goods.product_bindings.values()), bindings_before)
        response = self.update({"commodityAttribute": "主推", "revision": "stale"})
        self.assertEqual(response.status_code, 409)

    def test_forged_domain_and_standard_values_cannot_bypass_validation(self):
        before = ProductArchiveCommodity.objects.values().get(pk=self.goods.pk)
        for value in ["经济型商品", "普通商品", "推荐商品", "性价比王", "明星商品"]:
            changes = {"commodityAttribute": value, "name": "不应保存"}
            response = self.update(changes)
            self.assertEqual(response.status_code, 400, response.content)
            response = self.update({**changes, "productDomain": "自制设备"})
            self.assertEqual(response.status_code, 403 if self.has_domain_storage else 400, response.content)
            self.assertEqual(ProductArchiveCommodity.objects.values().get(pk=self.goods.pk), before)

    def test_standard_keeps_old_options_and_rejects_partner_values(self):
        if self.has_domain_storage:
            self.goods = ProductArchiveCommodity.objects.create(
                name="自制设备商品", short_name="自制设备", representative_product=self.standard,
            )
            ProductArchiveCommodityProduct.objects.create(commodity=self.goods, product=self.standard)
        else:
            ProductArchiveCommodityProduct.objects.filter(commodity=self.goods).update(product=self.standard)
            self.goods.representative_product = self.standard
            self.goods.save()
        for value, _ in ProductArchiveCommodity.STANDARD_ATTRIBUTE_CHOICES:
            self.assertEqual(self.update({"commodityAttribute": value}).status_code, 200)
        for value in self.options:
            response = self.update({"commodityAttribute": value})
            self.assertEqual(response.status_code, 400, response.content)
            response = self.update({"commodityAttribute": value, "productDomain": "合作设备"})
            self.assertEqual(response.status_code, 403 if self.has_domain_storage else 400, response.content)

    def test_create_uses_final_representative_and_defaults_pending(self):
        ProductArchiveCommodityProduct.objects.all().delete()
        payload = {
            "name": "新增合作商品", "shortName": "新增", "productIds": [self.standard.pk, self.partner.pk],
            "representativeProductId": self.partner.pk,
        }
        if self.has_domain_storage:
            existing_ids = list(ProductArchiveCommodity.objects.values_list("id", flat=True))
            response = self.request("post", payload)
            self.assertEqual(response.status_code, 400, response.content)
            self.assertIn("一个商品只能绑定同一产品域的产品", json.loads(response.content)["error"])
            self.assertEqual(list(ProductArchiveCommodity.objects.values_list("id", flat=True)), existing_ids)
            self.assertFalse(ProductArchiveCommodityProduct.objects.exists())
            payload["productIds"] = [self.partner.pk]
        response = self.request("post", payload)
        self.assertEqual(response.status_code, 201, response.content)
        item = json.loads(response.content)["item"]
        self.assertEqual(item["commodityAttribute"], "待评估")
        self.assertEqual(ProductArchiveCommodity.objects.get(pk=item["id"]).commodity_attribute, "待评估")

    def test_representative_change_checks_new_domain_and_rolls_back_invalid_write(self):
        if self.has_domain_storage:
            alternative = self.add_partner_alternative()
            before = ProductArchiveCommodity.objects.values().get(pk=self.goods.pk)
            bindings_before = list(self.goods.product_bindings.values())
            for changes in (
                {"commodityAttribute": "主推", "representativeProductId": self.standard.pk},
                {"productIds": [self.partner.pk, self.standard.pk]},
            ):
                response = self.update(changes, method="patch")
                self.assertEqual(response.status_code, 400, response.content)
                self.assertEqual(ProductArchiveCommodity.objects.values().get(pk=self.goods.pk), before)
                self.assertEqual(list(self.goods.product_bindings.values()), bindings_before)
            response = self.update({"representativeProductId": alternative.pk}, method="patch")
            self.assertEqual(response.status_code, 200, response.content)
            detail = json.loads(response.content)["item"]
            self.assertEqual(detail["representativeProductId"], alternative.pk)
            self.assertEqual(detail["commodityAttribute"], "待评估")
            return

        ProductArchiveCommodityProduct.objects.create(commodity=self.goods, product=self.standard, sort_order=0)
        response = self.update({"commodityAttribute": "主推", "representativeProductId": self.standard.pk})
        self.assertEqual(response.status_code, 400)
        self.goods.refresh_from_db()
        self.assertEqual(self.goods.representative_product_id, self.partner.pk)
        response = self.update({"representativeProductId": self.standard.pk}, method="patch")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.content)["item"]["commodityAttribute"], "普通商品")
        response = self.update({"productIds": [self.partner.pk], "representativeProductId": self.partner.pk})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.content)["item"]["commodityAttribute"], "待评估")

    def test_options_follow_hidden_canonical_representative_not_visible_product(self):
        if self.has_domain_storage:
            alternative = self.add_partner_alternative()
        else:
            alternative = self.standard
            ProductArchiveCommodityProduct.objects.create(commodity=self.goods, product=alternative, sort_order=0)
        item = commodity_to_dict(self.goods)
        with patch.object(commodity_views._views(), "request_is_product_archive_admin", return_value=False), \
             patch.object(commodity_views, "_scope_product_ids", return_value={alternative.pk}), \
             patch.object(commodity_views, "_commodity_edit_allowed", return_value=True):
            restricted = commodity_views._restrict_commodity_payload(self.factory.get("/api/product-archive/commodities/"), item)
        self.assertIsNone(restricted["representativeProductId"])
        self.assertTrue(restricted["representativeProductRestricted"])
        self.assertEqual(restricted["commodityAttributeOptions"], self.options)
        summary = commodity_summary_map([alternative])[alternative.pk]
        self.assertEqual(summary["commodityAttributeOptions"], self.options)
        self.assertEqual(self.update({"commodityAttribute": "明星商品"}).status_code, 400)
