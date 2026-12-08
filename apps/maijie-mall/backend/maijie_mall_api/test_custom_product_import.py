import json
from decimal import Decimal

from django.test import RequestFactory, TestCase

from .models import Category, Product, ProductAttribute, ProductMedia
from .views_catalog import custom_products, discount_products


class CustomProductImportTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.category = Category.objects.create(name="产品档案分类")

    def request(self, method, path, payload=None, *, admin=True):
        request_method = getattr(self.factory, method.lower())
        if method.lower() == "get":
            request = request_method(path, data=payload or {})
        else:
            request = request_method(path, data=json.dumps(payload or {}), content_type="application/json")
        request.auth_user_id = "custom-import-admin"
        request.auth_user_name = "定制商品管理员"
        request.auth_actor_user_id = ""
        request.auth_actor_name = ""
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = admin
        return request

    @staticmethod
    def response_json(response):
        return json.loads(response.content.decode("utf-8"))

    def archive_product(self, archive_id, *, name, status="active", category=None):
        return Product.objects.create(
            product_archive_id=archive_id,
            name=name,
            full_name=f"{name}完整名称",
            sku=f"ARCHIVE-{archive_id}",
            category=category or self.category,
            status=status,
            guide_price="2800.00",
            cost_price="1600.00",
        )

    def test_custom_source_options_include_active_products_and_mark_existing_copy(self):
        active = self.archive_product(91001, name="在售定制终端")
        retired = self.archive_product(91002, name="淘汰定制终端", status="inactive")
        imported = Product.objects.create(
            name="已录入定制终端",
            sku="CUSTOM-91001",
            category=self.category,
            status="active",
            is_custom_product=True,
            custom_origin_product=active,
        )

        response = custom_products(
            self.request("get", "/custom-products/source-options", {"page_size": 100}),
            action="source-options",
        )

        self.assertEqual(response.status_code, 200)
        rows = self.response_json(response)["data"]["items"]
        rows_by_archive_id = {row["product_archive_id"]: row for row in rows}
        self.assertEqual(set(rows_by_archive_id), {active.product_archive_id, retired.product_archive_id})
        self.assertTrue(rows_by_archive_id[active.product_archive_id]["already_imported"])
        self.assertEqual(rows_by_archive_id[active.product_archive_id]["imported_product_id"], imported.id)
        self.assertFalse(rows_by_archive_id[retired.product_archive_id]["already_imported"])

    def test_custom_source_options_filter_by_any_category_level(self):
        second = Category.objects.create(name="显示设备", parent=self.category)
        third = Category.objects.create(name="交互显示", parent=second)
        other_root = Category.objects.create(name="其他产品")
        included = self.archive_product(91501, name="交互显示终端", category=third)
        excluded = self.archive_product(91502, name="其他终端", category=other_root)

        response = custom_products(
            self.request("get", "/custom-products/source-options", {
                "category_id": second.id,
                "page_size": 100,
            }),
            action="source-options",
        )

        self.assertEqual(response.status_code, 200)
        archive_ids = {
            row["product_archive_id"]
            for row in self.response_json(response)["data"]["items"]
        }
        self.assertIn(included.product_archive_id, archive_ids)
        self.assertNotIn(excluded.product_archive_id, archive_ids)

    def test_active_archive_product_can_be_imported_once_as_custom_product(self):
        source = self.archive_product(92001, name="可定制讲台")
        ProductMedia.objects.create(product=source, type="image", url="/archive/92001/cover", sort_order=0)
        ProductAttribute.objects.create(product=source, attr_group="基础", attr_key="颜色", attr_value="黑色")

        first = custom_products(self.request("post", "/custom-products", {
            "product_archive_id": source.product_archive_id,
        }))
        second = custom_products(self.request("post", "/custom-products", {
            "product_archive_id": source.product_archive_id,
        }))

        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 200)
        first_data = self.response_json(first)["data"]
        second_data = self.response_json(second)["data"]
        self.assertEqual(first_data["id"], second_data["id"])
        copied = Product.objects.get(pk=first_data["id"])
        self.assertTrue(copied.is_custom_product)
        self.assertFalse(copied.is_discount)
        self.assertIsNone(copied.product_archive_id)
        self.assertEqual(copied.custom_origin_product_id, source.id)
        self.assertEqual(copied.guide_price, Decimal("2800.00"))
        self.assertEqual(copied.cost_price, Decimal("1600.00"))
        self.assertEqual(copied.media.get().url, "/archive/92001/cover")
        self.assertEqual(copied.attributes.get().attr_value, "黑色")
        self.assertEqual(Product.objects.filter(custom_origin_product=source, is_deleted=False).count(), 1)

    def test_discount_source_options_still_only_include_retired_products(self):
        active = self.archive_product(93001, name="在售产品")
        retired = self.archive_product(93002, name="淘汰产品", status="inactive")

        response = discount_products(
            self.request("get", "/discount-products/source-options", {"page_size": 100}),
            action="source-options",
        )

        self.assertEqual(response.status_code, 200)
        archive_ids = {
            row["product_archive_id"]
            for row in self.response_json(response)["data"]["items"]
        }
        self.assertNotIn(active.product_archive_id, archive_ids)
        self.assertIn(retired.product_archive_id, archive_ids)

    def test_import_requires_product_admin_permission(self):
        source = self.archive_product(94001, name="权限测试产品")

        response = custom_products(self.request(
            "post",
            "/custom-products",
            {"product_archive_id": source.product_archive_id},
            admin=False,
        ))

        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.response_json(response)["code"], "FORBIDDEN")
