import json
from unittest.mock import patch

from django.db import connection
from django.test import RequestFactory, TestCase
from django.test.utils import CaptureQueriesContext

from .models import Category, Product, ProductMedia
from .serializers import category_out
from .views_catalog import _storefront_category_counts, categories


class CategoryLoadingTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.domain = Category.objects.create(
            name="自制设备", source_origin="product_archive", display_order=10,
        )
        self.parent = Category.objects.create(
            name="讲台系列", parent=self.domain, source_origin="product_archive", display_order=10,
        )

    def request(self, **params):
        request = self.factory.get("/categories", {"local_only": "true", **params})
        request.auth_user_id = "category-loading-user"
        return request

    @staticmethod
    def data(response):
        return json.loads(response.content)["data"]

    @patch("maijie_mall_api.views_catalog.require_any_permission")
    @patch("maijie_mall_api.views_catalog.sync_product_catalog")
    def test_local_tree_query_count_does_not_grow_with_category_count(self, sync, _user):
        def read_tree():
            with CaptureQueriesContext(connection) as queries:
                response = categories(self.request(include_inactive="true"))
            self.assertEqual(response.status_code, 200, response.content)
            return self.data(response), len(queries)

        _, small_count = read_tree()
        leaves = Category.objects.bulk_create([
            Category(name=f"分类-{index}", parent=self.parent, source_origin="product_archive", display_order=index)
            for index in range(60)
        ])
        products = Product.objects.bulk_create([
            Product(
                name=f"产品-{index}", category=leaf, status="active",
                commodity_info={"id": index + 1, "parameters": "不应在统计时载入的参数" * 1000},
            )
            for index, leaf in enumerate(leaves)
        ])
        ProductMedia.objects.bulk_create([
            ProductMedia(product=product, type="image", url=f"/images/{product.id}.png")
            for product in products
        ])

        rows, large_count = read_tree()

        self.assertEqual(small_count, 3)
        self.assertEqual(large_count, small_count)
        domain = next(row for row in rows if row["id"] == self.domain.id)
        self.assertEqual(domain["product_count"], 60)
        self.assertEqual(len(domain["children"][0]["children"]), 60)
        self.assertTrue(domain["image_url"].startswith("/images/"))
        sync.assert_not_called()

    @patch("maijie_mall_api.views_catalog.require_any_permission")
    def test_batched_tree_preserves_order_visibility_and_pending_rules(self, _user):
        for name, source, status, override, order in [
            ("启用档案类目", "product_archive", "active", "", 20),
            ("手动停用档案类目", "product_archive", "inactive", "inactive", 10),
            ("旧档案类目", "product_archive", "inactive", "", 30),
            ("历史类目", "legacy", "active", "", 40),
            ("待转正类目", "temp_pending", "active", "", 50),
            ("商城新增", "local", "active", "", 5),
        ]:
            Category.objects.create(
                name=name, parent=self.parent, source_origin=source, status=status,
                mall_status_override=override, display_order=order,
            )

        for include_inactive in (False, True):
            for include_pending in (False, True):
                with self.subTest(inactive=include_inactive, pending=include_pending):
                    params = {
                        "include_inactive": str(include_inactive).lower(),
                        "include_pending": str(include_pending).lower(),
                    }
                    rows = self.data(categories(self.request(**params)))
                    actual = next(row for row in rows if row["id"] == self.domain.id)
                    expected = category_out(
                        self.domain, include_inactive=include_inactive, include_pending=include_pending,
                    )
                    expected["category_max_depth"] = 4
                    expected["image_url"] = None
                    self.assertEqual(actual, expected)

    def test_lightweight_counts_still_deduplicate_commodities_at_each_level(self):
        first = Category.objects.create(name="讲台一", parent=self.parent)
        second = Category.objects.create(name="讲台二", parent=self.parent)
        for leaf in (first, first, second):
            Product.objects.create(
                name="同一商品的不同产品", category=leaf, status="inactive", commodity_info={"id": "shared"},
            )
        Product.objects.create(name="未归商品的自制产品", category=first, status="active")
        Product.objects.create(name="已删除商品", category=first, status="active", is_deleted=True, commodity_info={"id": "deleted"})
        other_domain = Category.objects.create(name="合作设备", source_origin="product_archive")
        Product.objects.create(name="外购独立产品", category=other_domain, status="active")

        counts = _storefront_category_counts()

        self.assertEqual({key: counts[key] for key in (first.id, second.id, self.parent.id, self.domain.id, other_domain.id)}, {
            first.id: 1, second.id: 1, self.parent.id: 1, self.domain.id: 1, other_domain.id: 1,
        })
