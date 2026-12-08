import json
from types import SimpleNamespace
from unittest.mock import patch

from django.test import RequestFactory, TestCase

from .models import Category, Product
from .product_archive_promotion import build_product_archive_payload
from .product_source import _fetch_catalog, _upsert_products
from .serializers import category_path
from .views_catalog import categories, products


class FourthCategoryTests(TestCase):
    @staticmethod
    def archive_node(path, order=0):
        return {
            "id": order + 1, "level": len(path), "sortOrder": order, **dict(zip(
                ("productDomain", "levelTwo", "levelThree", "levelFour"), path)),
        }

    @staticmethod
    def request(path, params):
        req = RequestFactory().get(path, params)
        req.auth_user_id = "fourth-category-reviewer"
        req.auth_user_name = "分类检查"
        req.auth_can_use_system_admin = True
        return req

    def test_archive_to_storefront_and_promotion(self):
        prefix = ("四级测试域", "系列")
        branch_a, branch_b = (*prefix, "分类甲"), (*prefix, "分类乙")
        paths = [prefix[:1], prefix, branch_a, branch_b, (*branch_a, "同名"), (*branch_b, "同名"),
                 (*branch_a, "默认分类"), (*branch_a, "默认分类2")]
        entries = [self.archive_node(path, index) for index, path in enumerate(paths)]
        rows = [{"id": i, "product_domain": p[0], "category_a": p[1], "category_b": p[2],
                 "levelFour": p[3] if len(p) == 4 else "", "is_active": True, "label": str(i)}
                for i, p in enumerate((branch_a, (*branch_a, "同名"), (*branch_b, "同名")), 1)]

        def fetch(route):
            if route.startswith("products/"):
                return {"items": rows, "total": len(rows)}
            self.assertTrue(route.startswith("categories/"))
            batch = entries[:4] if "page=1&" in route else entries[4:]
            return {"items": batch, "total": len(entries)}

        with patch("maijie_mall_api.product_source._request_json", side_effect=fetch):
            for _ in range(2):
                _upsert_products(*_fetch_catalog())
        linked = dict(Product.objects.filter(product_archive_id__isnull=False).values_list("product_archive_id", "category_id"))
        self.assertEqual(len(set(linked.values())), 3)
        third, leaf = Category.objects.get(pk=linked[1]), Category.objects.get(pk=linked[2])
        self.assertEqual(category_path(third), list(branch_a))
        self.assertEqual(category_path(leaf), list(branch_a) + ["同名"])
        tree = json.loads(categories(self.request("/categories", {"local_only": 1})).content)["data"]
        root = next(node for node in tree if node["name"] == prefix[0])
        self.assertEqual(root["product_count"], 3)
        branch = root["children"][0]["children"][0]
        self.assertEqual(branch["product_count"], 2)
        self.assertEqual([(item["name"], item["product_count"]) for item in branch["children"]],
                         [("同名", 1), ("默认分类", 0), ("默认分类2", 0)])
        with patch("maijie_mall_api.views_catalog.sync_product_catalog", return_value={}):
            for category, count in ((root, 3), (branch, 2), (branch["children"][0], 1)):
                result = products(self.request("/products", {
                    "mall_visible": 1, "category_id": category["id"], "view": "summary",
                }))
                self.assertEqual(result.status_code, 200, result.content)
                data = json.loads(result.content)["data"]
                self.assertEqual(data["total"], count)
            self.assertEqual(data["items"][0]["category_path"], list(branch_a) + ["同名"])
        for expected in (branch_a, (*branch_a, "同名")):
            conversion = SimpleNamespace(snapshot={"classification": {"targetCategory": {"names": list(expected)}}})
            payload = build_product_archive_payload(conversion)["product"]
            self.assertEqual(payload["category"], branch_a[-1])
            self.assertEqual(payload.get("levelFour", ""), expected[3] if len(expected) == 4 else "")
