import json
from unittest.mock import patch

from django.test import RequestFactory, TestCase
from django.urls import resolve

from .models import Category, MallPricePreference, Product, ProductMedia
from .views_catalog import product_options, products


class ProductOptionTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        category = Category.objects.create(name="配件", status="inactive")
        self.first = Product.objects.create(
            product_archive_id=9001, name="显示屏", category=category, status="active",
            guide_price="2000", salesperson_price="1200", a1_price="800", a0_price="500", bom_price="400",
        )
        self.second = Product.objects.create(
            product_archive_id=9002, name="支架", category=category, status="inactive",
            guide_price="0", salesperson_price="0",
        )
        ProductMedia.objects.create(product=self.first, type="image", url="/screen.webp")
        Product.objects.create(product_archive_id=9003, name="已删除", category=category, is_deleted=True)
        Product.objects.create(product_archive_id=9004, name="折扣", category=category, is_discount=True)
        Product.objects.create(product_archive_id=9005, name="定制", category=category, is_custom_product=True)
        Product.objects.create(pk=9006, name="商城本地编号", category=category)

    def request(self, values=None, *, admin=False, identity="option-tester", method="get", path="/products/options"):
        request = getattr(self.factory, method)(path, data=values or {})
        request.auth_user_id = identity
        request.auth_can_use_system_admin = admin
        return request

    @patch("maijie_mall_api.views_catalog.sync_product_catalog")
    def test_batch_matches_existing_summary_and_personal_price_without_sync(self, sync_catalog):
        preference = MallPricePreference(price_type="salesperson", salesperson_adjustment="10")
        with patch("maijie_mall_api.views_catalog.user_price_preference", return_value=(preference, True)):
            response = product_options(self.request({"product_archive_ids": "9002,9001,9002,9003,9004,9005,9006"}))
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response["Cache-Control"], "private, no-store")
            items = json.loads(response.content)["data"]
            self.assertEqual([row["id"] for row in items], [self.second.id, self.first.id])
            self.assertEqual(items[1]["display_price"], 1320.0)
            self.assertNotIn("a0_price", items[1])
            self.assertNotIn("bom_price", items[1])
            for archive_id, actual in zip((9002, 9001), items):
                old = products(self.request({
                    "product_archive_id": archive_id, "source_only": 1,
                    "mall_price_context": "true", "view": "summary", "page_size": 1,
                }, path="/products"))
                self.assertEqual(actual, json.loads(old.content)["data"]["items"][0])
        sync_catalog.assert_not_called()

    def test_admin_prices_are_authorized_through_public_route(self):
        match = resolve("/api/maijie-mall/products/options")
        response = match.func(self.request({"product_archive_ids": "9001"}, admin=True))
        self.assertEqual(response.status_code, 200)
        option = json.loads(response.content)["data"][0]
        self.assertEqual(option["a0_price"], 500.0)
        self.assertEqual(option["bom_price"], 400.0)

    def test_input_bounds_authentication_and_methods(self):
        for invalid in ("", "0", "9001,", "1e2", "１２", "9223372036854775808", ",".join(["1"] * 101)):
            with self.subTest(value=invalid):
                response = product_options(self.request({"product_archive_ids": invalid}))
                self.assertEqual(response.status_code, 422)
        self.assertEqual(product_options(self.request({"product_archive_ids": "9001"}, identity="")).status_code, 401)
        self.assertEqual(product_options(self.request({"product_archive_ids": "9001"}, method="post")).status_code, 405)
        response = product_options(self.request({"product_archive_ids": "7654321"}))
        self.assertEqual(json.loads(response.content)["data"], [])
