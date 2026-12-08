import json
from unittest.mock import patch

from django.test import RequestFactory, TestCase

from .dev_management_source import DevManagementRequirementError
from .models import AppUser, Category, Product, Role
from .views_product_requirement_overview import product_requirement_overview, product_requirement_scope_options, CATEGORY_SOURCE_ID


class ProductRequirementOverviewTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.user = AppUser.objects.create(auth_user_id="overview-user", name="提议用户")
        Role.objects.get(code="salesperson").users.add(self.user)
        self.denied = AppUser.objects.create(auth_user_id="denied-user", name="未授权")
        category = Category.objects.create(name="讲台产品")
        self.product = Product.objects.create(category=category, name="讲台甲", product_archive_id=101)
        Product.objects.create(category=category, name="讲台乙", product_archive_id=102)
        Product.objects.create(category=category, name="已删除产品", product_archive_id=103, is_deleted=True)
        Product.objects.create(category=category, name="本地临时产品")

    def request(self, scope="all", user="overview-user", proxy=False):
        request = self.factory.get("/api/maijie-mall/product-requirements/overview", {"scope": scope})
        request.auth_user_id = user
        request.auth_user_name = "提议用户"
        request.auth_can_use_system_admin = False
        request.auth_is_proxy = proxy
        request.auth_actor_user_id = "admin-actor" if proxy else ""
        return request

    def record(self, id=1, product=101, stage="待审核", user="overview-user", **extra):
        return {"requirementId": id, "productArchiveId": product, "createdByUserId": user,
                "stage": stage, "title": "讲台改进", "createdAt": "2026-10-22T01:00:00Z", **extra}

    @patch("maijie_mall_api.views_product_requirement_overview.request_requirement_json")
    def test_batches_product_scope_deduplicates_and_preserves_content(self, remote):
        remote.return_value = {"items": [self.record(), self.record(), self.record(2, product=102),
            self.record(3, stage="已驳回"), self.record(4, product=103), self.record(5, product=999)]}
        response = product_requirement_overview(self.request())
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.content)["data"]
        self.assertEqual([row["requirementId"] for row in data["items"]], [2, 1])
        self.assertEqual(data["total"], 2)
        self.assertEqual(data["items"][1]["mallProductId"], self.product.pk)
        self.assertEqual(data["items"][1]["sourceId"], "product-card:archive-product:101")
        self.assertEqual(remote.call_count, 2)
        self.assertEqual(remote.call_args_list[0].kwargs["query"]["productArchiveIds"], "101,102")
        self.assertEqual(response["Cache-Control"], "private, no-store")

    @patch("maijie_mall_api.views_product_requirement_overview.request_requirement_json")
    def test_mine_preserves_rejection_but_never_another_users_record(self, remote):
        remote.return_value = {"items": [self.record(stage="已驳回", rejectionReason="补充说明"), self.record(2, user="other")]}
        response = product_requirement_overview(self.request("mine", proxy=True))
        items = json.loads(response.content)["data"]["items"]
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["rejectionReason"], "补充说明")
        self.assertEqual(remote.call_args.kwargs["query"]["scope"], "mine")

    @patch("maijie_mall_api.views_product_requirement_overview.request_requirement_json")
    def test_requires_mall_permission_including_proxy_target(self, remote):
        for user, proxy, expected in [("", False, 401), ("denied-user", False, 403), ("denied-user", True, 403)]:
            with self.subTest(user=user, proxy=proxy):
                self.assertEqual(product_requirement_overview(self.request(user=user, proxy=proxy)).status_code, expected)
        remote.assert_not_called()

    @patch("maijie_mall_api.views_product_requirement_overview.request_requirement_json")
    def test_empty_product_catalog_still_returns_category_proposals(self, remote):
        self.assertEqual(product_requirement_overview(self.request("invalid")).status_code, 422)
        remote.assert_not_called()
        Product.objects.update(is_deleted=True)
        remote.return_value = {"items": [{**self.record(product=None, productScopeLevel="categoryA"), "product": {
            "productDomain": "教育", "categoryA": "讲台系列", "categoryB": "",
        }}]}
        data = json.loads(product_requirement_overview(self.request()).content)["data"]
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["items"][0]["mallProductName"], "教育 / 讲台系列")
        self.assertEqual(remote.call_args.kwargs["query"]["sourceId"], CATEGORY_SOURCE_ID)

    @patch("maijie_mall_api.views_product_requirement_overview.PRODUCT_BATCH_SIZE", 1)
    @patch("maijie_mall_api.views_product_requirement_overview.request_requirement_json")
    def test_failed_later_batch_never_returns_partial_success(self, remote):
        remote.side_effect = [{"items": [self.record()]}, DevManagementRequirementError("暂时不可用", 503)]
        response = product_requirement_overview(self.request())
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("data", json.loads(response.content))
        self.assertEqual(remote.call_count, 2)

    @patch("maijie_mall_api.views_product_requirement_overview.request_requirement_json", return_value={})
    def test_invalid_upstream_response_is_an_error(self, remote):
        self.assertEqual(product_requirement_overview(self.request()).status_code, 502)

    @patch("maijie_mall_api.views_product_requirement_overview.request_requirement_json")
    def test_category_filters_ownership_rejection_and_source(self, remote):
        category = self.record(10, product=None, productScopeLevel="categoryA")
        remote.side_effect = lambda request, **kwargs: {"items": [] if kwargs.get("query", {}).get("productArchiveIds") else [
            category, category, {**category, "requirementId": 11, "createdByUserId": "other"},
            {**category, "requirementId": 12, "stage": "已驳回"}, self.record(99),
        ]}
        all_rows = json.loads(product_requirement_overview(self.request()).content)["data"]["items"]
        self.assertEqual([row["requirementId"] for row in all_rows], [11, 10])
        mine = json.loads(product_requirement_overview(self.request("mine", proxy=True)).content)["data"]["items"]
        self.assertEqual([row["requirementId"] for row in mine], [12, 10])
        self.assertTrue(all(row["sourceId"] == CATEGORY_SOURCE_ID for row in mine))

    @patch("maijie_mall_api.views_product_requirement_overview.request_requirement_json")
    def test_scope_options_are_permission_checked_and_include_real_taxonomy(self, remote):
        self.assertEqual(product_requirement_scope_options(self.request(user="denied-user")).status_code, 403)
        remote.assert_not_called()
        remote.return_value = {"taxonomy": [{"productDomain": "教育", "categoryA": "讲台系列", "categoryB": "讲台产品"}]}
        result = product_requirement_scope_options(self.request())
        self.assertEqual(result.status_code, 200)
        data = json.loads(result.content)["data"]
        self.assertEqual(data["taxonomy"], remote.return_value["taxonomy"])
        self.assertEqual({row["product_archive_id"] for row in data["products"]}, {101, 102})
