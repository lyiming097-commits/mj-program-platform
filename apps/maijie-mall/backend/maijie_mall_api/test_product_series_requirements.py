import json
from unittest.mock import patch

from django.test import RequestFactory, TestCase

from .dev_management_source import DevManagementRequirementError
from .models import AppUser, Role
from .views_feedback import product_feedback_title_sequence
from .views_product_requirements import product_requirements


class ProductSeriesRequirementTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        user = AppUser.objects.create(auth_user_id="series-user", name="系列提议人")
        Role.objects.get(code="salesperson").users.add(user)
        AppUser.objects.create(auth_user_id="denied-series-user", name="未授权")
        self.scope = {
            "sourceId": "product-category-proposals", "productScopeLevel": "categoryB",
            "productDomain": "自制设备", "categoryA": "智能讲台系列产品", "categoryB": "讲台系列产品",
        }

    def request(self, method="get", data=None, user="series-user", proxy=False):
        if method == "get":
            request = self.factory.get("/product-requirements", data or {})
        else:
            request = self.factory.post("/product-requirements", json.dumps(data), content_type="application/json")
        request.auth_user_id = user
        request.auth_can_use_system_admin = False
        request.auth_is_proxy = proxy
        request.auth_actor_user_id = "admin-actor" if proxy else ""
        return request

    def record(self, id=1, **changes):
        return {
            "requirementId": id, "productArchiveId": None, "productScopeLevel": "categoryB",
            "product": {key: self.scope[key] for key in ("productDomain", "categoryA", "categoryB")},
            "stage": "待审核", **changes,
        }

    @patch("maijie_mall_api.views_product_requirements.request_requirement_json")
    def test_each_level_has_an_independent_exact_category_count(self, remote):
        fields = ("productDomain", "categoryA", "categoryB", "levelFour")
        path = ("自制设备", "智能讲台系列产品", "讲台系列产品", "移动式")
        records = [self.record(index + 1, productScopeLevel=level,
                   product=dict(zip(fields[:index + 1], path[:index + 1])))
                   for index, level in enumerate(fields)]
        for index, level in enumerate(fields):
            scope = {"sourceId": "product-category-proposals", "productScopeLevel": level,
                     **dict(zip(fields[:index + 1], path[:index + 1]))}
            sibling = {**records[index], "requirementId": 50,
                       "product": {**records[index]["product"], "productDomain": "合作设备"}}
            remote.return_value = {"items": [*records, sibling, self.record(60, productArchiveId=88)]}
            with self.subTest(level=level):
                response = product_requirements(self.request(data=scope))
                self.assertEqual(response.status_code, 200)
                self.assertEqual(json.loads(response.content)["data"], {"items": [records[index]], "total": 1})

    @patch("maijie_mall_api.views_product_requirements.request_requirement_json")
    def test_fourth_scope_never_collects_parent_or_same_named_sibling(self, remote):
        scope = {**self.scope, "levelFour": "标准", "productScopeLevel": "levelFour"}
        product = {key: scope[key] for key in ("productDomain", "categoryA", "categoryB", "levelFour")}
        selected = self.record(1, product=product, productScopeLevel="levelFour")
        remote.return_value = {"items": [selected, self.record(2),
            self.record(3, product={**product, "categoryB": "其他系列"}, productScopeLevel="levelFour")]}
        response = product_requirements(self.request(data=scope))
        self.assertEqual(json.loads(response.content)["data"]["items"], [selected])

    @patch("maijie_mall_api.views_product_requirements.request_requirement_json")
    def test_exact_series_excludes_siblings_same_named_leaves_parent_and_products(self, remote):
        remote.return_value = {"items": [self.record(),
            self.record(2, product={**self.record()["product"], "categoryB": "演讲台系列产品"}),
            self.record(3, product={**self.record()["product"], "productDomain": "合作设备"}),
            self.record(4, product={**self.record()["product"], "categoryA": "其他系列"}),
            self.record(5, productArchiveId=88, productScopeLevel="product"),
            self.record(6, productScopeLevel="categoryA"),
        ]}
        response = product_requirements(self.request(data={**self.scope, "scope": "all"}))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.content)["data"], {"items": [self.record()], "total": 1})
        self.assertEqual(response["Cache-Control"], "private, no-store")
        self.assertEqual(remote.call_args.kwargs["query"], {
            "sourceId": "product-category-proposals", "scope": "all", "productArchiveIds": None,
        })

    @patch("maijie_mall_api.views_product_requirements.request_requirement_json")
    def test_mine_keeps_rejected_and_forwards_real_actor_scope(self, remote):
        remote.return_value = {"items": [self.record(stage="已驳回")]}
        response = product_requirements(self.request(data={**self.scope, "scope": "mine"}, proxy=True))
        self.assertEqual(json.loads(response.content)["data"]["items"][0]["stage"], "已驳回")
        self.assertEqual(remote.call_args.kwargs["query"]["scope"], "mine")

    @patch("maijie_mall_api.views_product_requirements.request_requirement_json")
    def test_invalid_or_mixed_scopes_fail_before_remote_request(self, remote):
        for overrides in ({"productScopeLevel": "product"}, {"categoryA": ""}, {"categoryB": ""},
                          {"productArchiveIds": "88"}, {"sourceId": "product-card:commodity:9"},
                          {"productScopeLevel": "categoryA"}, {"categoryB": "x" * 256}):
            with self.subTest(overrides=overrides):
                self.assertEqual(product_requirements(self.request(data={**self.scope, **overrides})).status_code, 422)
        remote.assert_not_called()

    @patch("maijie_mall_api.views_product_requirements.request_requirement_json")
    def test_requires_login_and_target_mall_permission(self, remote):
        for user, proxy, expected in [("", False, 401), ("denied-series-user", False, 403), ("denied-series-user", True, 403)]:
            self.assertEqual(product_requirements(self.request(data=self.scope, user=user, proxy=proxy)).status_code, expected)
        remote.assert_not_called()

    @patch("maijie_mall_api.views_product_requirements.request_requirement_json")
    def test_upstream_failure_is_not_an_empty_series(self, remote):
        remote.side_effect = DevManagementRequirementError("提议服务暂不可用", 503)
        self.assertEqual(product_requirements(self.request(data=self.scope)).status_code, 503)
        remote.side_effect = None
        remote.return_value = {"items": None}
        self.assertEqual(product_requirements(self.request(data=self.scope)).status_code, 502)

    @patch("maijie_mall_api.views_product_requirements.request_requirement_json")
    def test_create_reuses_category_contract_without_concrete_product(self, remote):
        remote.return_value = {"requirementId": 101, "stage": "待审核"}
        payload = {**self.scope, "idempotencyKey": "series-101", "title": "系列改进", "description": "全系列优化", "expectedOutcome": "统一改进"}
        self.assertEqual(product_requirements(self.request("post", payload)).status_code, 201)
        self.assertEqual(remote.call_args.kwargs["payload"], {key: value for key, value in payload.items() if key != "idempotencyKey"})
        self.assertNotIn("productArchiveId", remote.call_args.kwargs["payload"])

    @patch("maijie_mall_api.views_feedback.request_requirement_json")
    def test_title_sequence_uses_series_path(self, remote):
        remote.return_value = {"dateCode": "261104", "sequence": 1}
        scope = {key: value for key, value in self.scope.items() if key != "sourceId"}
        payload = {**scope, "titlePrefix": "系列改进"}
        self.assertEqual(product_feedback_title_sequence(self.request("post", payload)).status_code, 200)
        self.assertEqual(remote.call_args.kwargs["payload"], payload)
