"""Storefront identity searches must not merge nearby styles/model numbers."""

import json
from unittest.mock import patch

from django.test import RequestFactory, SimpleTestCase, TestCase

from .models import Category, Product
from .search_utils import filter_queryset_search, matches_search
from .views_catalog import products


class StorefrontSearchMatchingTests(SimpleTestCase):
    def test_style_and_model_are_not_corrected(self):
        for query, candidate in (
            ("尊享款讲台", "乐享款讲台-001（1.4米）"),
            ("尊享款讲台", "智享款讲台-001（1.4米）"),
            ("尊享款讲台-001", "尊享款讲台-002（1.4米）"),
            ("尊享款讲台-001", "尊享款讲台-003（1.4米）"),
            ("尊享款讲台-001", "尊享款讲台-004（1.4米）"),
            ("尊享款讲台-001", "乐享款讲台-001（1.4米）"),
            ("尊享款讲坛", "尊享款讲台"),
            ("尊享讲台", "尊享款讲台"),
            ("尊享款讲台2", "尊享款讲台"),
        ):
            with self.subTest(query=query, candidate=candidate):
                self.assertFalse(matches_search(query, candidate, allow_typos=False))
                self.assertTrue(matches_search(query, candidate))

    def test_normalization_initials_and_nouns_are_preserved(self):
        for query, candidate in (
            ("尊享款讲台-001", "尊享款讲台-001（1.4米）"),
            (" 尊享款 讲台－００１ ", "尊享款讲台-001（1.4米）"),
            ("ZXKJT-001", "尊享款讲台-001（1.4米）"),
            ("ＡＢＣ－００１", "abc-001"),
            ("ab c-001", "ABC - 001"),
            ("桌子", "固定排桌"),
            ("椅子", "学生椅"),
        ):
            with self.subTest(query=query):
                self.assertTrue(matches_search(query, candidate, allow_typos=False))
        self.assertFalse(matches_search("电子", "电源插座", allow_typos=False))

    def test_chinese_query_does_not_expand_to_shared_initials(self):
        self.assertFalse(matches_search("尊享款讲台", "智享款讲台", allow_typos=False))
        self.assertTrue(matches_search("zxkjt", "智享款讲台", allow_typos=False))

    def test_fields_and_original_initials_never_join_in_strict_mode(self):
        for query, values in (("abcdef", ("abc", "def")), ("尊享zx", ("尊享",))):
            with self.subTest(query=query):
                self.assertFalse(matches_search(query, *values, allow_typos=False))
                self.assertTrue(matches_search(query, *values))

    def test_empty_keyword_and_empty_fields(self):
        self.assertTrue(matches_search(" \t ", None, "", allow_typos=False))
        self.assertFalse(matches_search("尊享款讲台", None, "", allow_typos=False))


class StorefrontSearchEndpointTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.domain = Category.objects.create(name="自制设备", status="active")
        cls.second = Category.objects.create(name="讲台系列产品", parent=cls.domain, status="active")
        cls.third = Category.objects.create(name="讲台", parent=cls.second, status="active")
        cls.leaf = Category.objects.create(name="普通讲台", parent=cls.third, status="active")
        cls.other = Category.objects.create(name="合作设备", status="active")
        cls.members = {}
        commodity_id = 100
        for style, numbers in (("尊享", (1, 2, 3, 4)), ("智享", (1, 2, 3, 4, 5)), ("乐享", (1, 2, 3, 5, 6, 7))):
            for number in numbers:
                commodity_id += 1
                name = f"{style}款讲台-{number:03d}"
                cls.members[name] = []
                for index, length in enumerate(("1.2", "1.4")):
                    row = Product.objects.create(
                        name=f"{name}（{length}米）", full_name=f"{name}（{length}米）",
                        category=cls.leaf, status="active", product_archive_id=commodity_id * 10 + index,
                        guide_price=100 + index * 100,
                        commodity_info={"id": commodity_id, "name": name, "shortName": name,
                                        "sortOrder": index, "isRepresentative": index == 0},
                    )
                    cls.members[name].append(row)

    def setUp(self):
        self.factory = RequestFactory()
        sync = patch("maijie_mall_api.views_catalog.sync_product_catalog", return_value=(0, False))
        self.sync = sync.start()
        self.addCleanup(sync.stop)

    def search(self, keyword, **overrides):
        # Same query contract as MallHome and SolutionMallPickerDrawer. No
        # archive sync or production authentication/network in these fixtures.
        params = {"keyword": keyword, "mall_visible": "true", "status": "active",
                  "view": "summary", "page": 1, "page_size": 100}
        params.update(overrides)
        request = self.factory.get("/api/maijie-mall/products", params)
        request.auth_user_id = "storefront-search-test"
        request.auth_user_name = "搜索测试"
        request.auth_actor_user_id = ""
        request.auth_actor_name = ""
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = True
        response = products(request)
        data = json.loads(response.content)
        self.assertEqual(response.status_code, 200, data)
        return data["data"]

    def test_mall_and_solution_picker_keywords(self):
        expected = {
            "尊享款讲台": {f"尊享款讲台-{n:03d}" for n in (1, 2, 3, 4)},
            "尊享款讲台-001": {"尊享款讲台-001"},
            "乐享款讲台-001": {"乐享款讲台-001"},
            "尊享款讲台-009": set(),
        }
        for params in ({}, {"commodity_only": "1", "category_id": self.domain.id}):
            for keyword, names in expected.items():
                with self.subTest(keyword=keyword, params=params):
                    result = self.search(keyword, **params)
                    self.assertEqual(result["total"], len(names))
                    self.assertEqual({row["name"] for row in result["items"]}, names)

    def test_aggregation_members_and_price_are_preserved(self):
        result = self.search("尊享款讲台-001")
        card = result["items"][0]
        self.assertTrue(card["is_commodity"])
        self.assertEqual({p["id"] for p in card["commodity_products"]},
                         {p.id for p in self.members["尊享款讲台-001"]})
        self.assertEqual(float(card["guide_price"]), 100)

    def test_fourth_level_category_filter_and_pagination(self):
        for category in (self.domain, self.second, self.third, self.leaf):
            with self.subTest(category=category.name):
                result = self.search("尊享款讲台", category_id=category.id, page_size=2, page=2)
                self.assertEqual(result["total"], 4)
                self.assertEqual([row["name"] for row in result["items"]],
                                 ["尊享款讲台-003", "尊享款讲台-004"])
        self.assertEqual(self.search("尊享款讲台", category_id=self.other.id)["total"], 0)

    def test_empty_keyword_keeps_all_cards(self):
        self.assertEqual(self.search("")["total"], 15)
        self.assertEqual(self.search(" \t ")["total"], 15)

    def test_each_existing_search_field_matches_without_cross_field_join(self):
        for field in ("name", "full_name", "kingdee_code", "sku", "brand", "model"):
            values = {"name": "无关产品", "category": self.other, "status": "active", field: "FIELD-IDENTITY-001"}
            row = Product.objects.create(**values)
            with self.subTest(field=field):
                result = self.search("field-identity-001")
                self.assertEqual([item["id"] for item in result["items"]], [row.id])
            row.delete()
        Product.objects.create(name="FIELD-", full_name="IDENTITY-001", category=self.other, status="active")
        self.assertEqual(self.search("FIELD-IDENTITY-001")["total"], 0)

    def test_normalization_initials_and_colloquial_search_on_endpoint(self):
        for keyword in (" 尊享款 讲台－００１ ", "尊享款讲台-001"):
            self.assertEqual(self.search(keyword)["items"][0]["name"], "尊享款讲台-001")
            self.assertEqual(self.search(keyword)["total"], 1)
        self.assertEqual({row["name"] for row in self.search("ZXKJT-001")["items"]},
                         {"尊享款讲台-001", "智享款讲台-001"})
        table = Product.objects.create(name="固定排桌", category=self.other, status="active")
        self.assertEqual([row["id"] for row in self.search("桌子")["items"]], [table.id])

    def test_storefront_flag_spellings_and_non_storefront_compatibility(self):
        for flag in ("1", "true", "yes", "TRUE"):
            self.assertEqual(self.search("尊享款讲台-001", mall_visible=flag)["total"], 1)
        for flag in ("0", "false", ""):
            result = self.search("尊享款讲台-001", mall_visible=flag)
            self.assertIn("乐享款讲台-001（1.2米）", {row["name"] for row in result["items"]})
        local = Product.objects.create(name="尊享款讲台-002", category=self.other, status="active")
        result = self.search("尊享款讲台-001", local_only="true")
        self.assertEqual([row["id"] for row in result["items"]], [local.id])

    def test_discount_and_custom_storefront_use_same_identity_matching(self):
        for flag, field in (("discount", "is_discount"), ("custom", "is_custom_product")):
            exact = Product.objects.create(name="尊享款讲台-001", category=self.other, status="active", **{field: True})
            Product.objects.create(name="尊享款讲台-002", category=self.other, status="active", **{field: True})
            with self.subTest(flag=flag):
                result = self.search("尊享款讲台-001", **{flag: "true"})
                self.assertEqual([row["id"] for row in result["items"]], [exact.id])

    def test_visibility_and_unbound_self_made_rules_are_preserved(self):
        Product.objects.create(name="尊享款讲台-999", category=self.leaf, status="active")
        Product.objects.create(name="尊享款讲台-998", category=self.other, status="inactive")
        self.assertEqual(self.search("尊享款讲台")["total"], 4)
        self.second.status = "inactive"
        self.second.save(update_fields=["status"])
        self.assertEqual(self.search("尊享款讲台")["total"], 0)

    def test_queryset_default_keeps_fuzzy_behavior(self):
        query = Product.objects.filter(category=self.leaf)
        strict = filter_queryset_search(query, "尊享款讲台-001", ("name",), allow_typos=False)
        self.assertEqual(set(strict.values_list("id", flat=True)), {p.id for p in self.members["尊享款讲台-001"]})
        legacy = filter_queryset_search(query, "尊享款讲台-001", ("name",))
        self.assertEqual(legacy.count(), 12)
