import json
from unittest.mock import patch

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from . import views
from .models import ProductArchiveCategoryTree
from .test_support import AdminRequestFactory


class ProductListingSortTests(TestCase):
    def setUp(self):
        self.factory = AdminRequestFactory()
        ProductArchiveCategoryTree.objects.create(
            key="default",
            items=[
                {
                    "id": "DOMAIN-B",
                    "name": "域乙",
                    "children": [
                        {
                            "id": "LEVEL-TWO-Z",
                            "name": "二级乙",
                            "children": [
                                {"id": "LEVEL-THREE-Z", "name": "三级乙"},
                                {"id": "LEVEL-THREE-A", "name": "三级甲"},
                            ],
                        },
                        {
                            "id": "LEVEL-TWO-A",
                            "name": "二级甲",
                            "children": [],
                        },
                    ],
                },
                {
                    "id": "DOMAIN-A",
                    "name": "域甲",
                    "children": [],
                },
            ],
        )

    def add_product(self, code, *, name, short_name, domain="域乙", level_two="二级乙", category="三级乙", price=None):
        return views.upsert_product({
            "kingdeeCode": code,
            "name": name,
            "shortName": short_name,
            "productDomain": domain,
            "levelTwo": level_two,
            "category": category,
            "priceInfo": {"a1Approved": price} if price is not None else {},
        })

    def test_product_list_uses_category_tree_order_product_name_and_a1_price(self):
        products = [
            self.add_product("P-SAME-LOW", name="Bravo", short_name="Zulu", price=100),
            self.add_product("P-SAME-HIGH", name="Bravo", short_name="Alpha", price=200),
            self.add_product("P-ALPHA", name="Alpha", short_name="Zulu", price=999),
            self.add_product("P-NEXT-LEVEL-THREE", name="Aardvark", short_name="Zulu", category="三级甲"),
            self.add_product("P-NEXT-LEVEL-TWO", name="Aardvark", short_name="Zulu", level_two="二级甲", category=""),
            self.add_product("P-NEXT-DOMAIN", name="Aardvark", short_name="Zulu", domain="域甲", level_two="", category=""),
        ]

        response = views.products(self.factory.get("/api/product-archive/products/?page=1&pageSize=20"))
        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content.decode("utf-8"))

        self.assertEqual(
            [item["id"] for item in payload["items"]],
            [
                products[2].pk,
                products[1].pk,
                products[0].pk,
                products[3].pk,
                products[4].pk,
                products[5].pk,
            ],
        )

    def test_product_list_paginates_after_sorting(self):
        low = self.add_product("P-LOW", name="Same", short_name="Zulu", price=10)
        self.add_product("P-HIGH", name="Same", short_name="Alpha", price=20)
        self.add_product("P-OTHER", name="Zed", short_name="Aardvark", price=999)

        with patch(
            "product_archive.views.sort_product_rows_for_listing",
            side_effect=AssertionError("paginated products must not sort an in-memory full result"),
        ), CaptureQueriesContext(connection) as queries:
            response = views.products(self.factory.get("/api/product-archive/products/?page=2&pageSize=1"))
        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content.decode("utf-8"))

        self.assertEqual(payload["total"], 3)
        self.assertEqual(payload["totalPages"], 3)
        self.assertEqual([item["id"] for item in payload["items"]], [low.pk])
        product_queries = [
            query["sql"]
            for query in queries.captured_queries
            if 'FROM "product_archive_product"' in query["sql"]
        ]
        self.assertTrue(any("LIMIT 1 OFFSET 1" in sql for sql in product_queries))

    def test_database_sort_keeps_decimal_text_compatibility(self):
        scientific = self.add_product(
            "P-SCIENTIFIC",
            name="Same",
            short_name="Scientific",
            price="2e2",
        )
        comma = self.add_product(
            "P-COMMA",
            name="Same",
            short_name="Comma",
            price="1,50",
        )
        normal = self.add_product(
            "P-NORMAL",
            name="Same",
            short_name="Normal",
            price="100",
        )

        response = views.products(self.factory.get("/api/product-archive/products/?page=1&pageSize=20"))
        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content.decode("utf-8"))
        self.assertEqual(
            [item["id"] for item in payload["items"]],
            [scientific.pk, comma.pk, normal.pk],
        )
