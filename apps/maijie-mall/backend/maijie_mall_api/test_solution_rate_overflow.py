import json
from decimal import Decimal

from django.test import RequestFactory, TestCase

from .api_utils import current_user
from .models import Opportunity, Solution, SolutionItem
from .views_sales import solutions


class SolutionRateOverflowTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.user = current_user(self.request("get", "/auth/me"))
        self.opportunity = Opportunity.objects.create(
            name="方案汇总比例测试",
            customer_name="测试客户",
            owner=self.user,
            created_by=self.user,
            order_type="项目销售",
        )
        self.solution = Solution.objects.create(
            opportunity=self.opportunity,
            name="项目销售方案",
            created_by=self.user,
            review_status="draft",
            version_no=0,
        )

    def request(self, method, path, payload=None):
        request_method = getattr(self.factory, method.lower())
        if method.lower() == "get":
            request = request_method(path, data=payload or {})
        else:
            request = request_method(path, data=json.dumps(payload or {}), content_type="application/json")
        request.auth_user_id = "solution-rate-user"
        request.auth_user_name = "方案比例测试用户"
        request.auth_actor_user_id = ""
        request.auth_actor_name = ""
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = True
        return request

    def save_version(self, item):
        return solutions(
            self.request("post", f"/solutions/{self.solution.id}/versions", {
                "name": self.solution.name,
                "change_description": "验证未设置拟中标价时的汇总",
                "classroom_configs": {"标准教室": {"count": 1}},
                "quote_units": [],
                "items": [item],
            }),
            solution_id=self.solution.id,
            action="versions",
        )

    def test_zero_legacy_bid_price_uses_current_project_pricing_formula(self):
        response = self.save_version({
            "snapshot_json": {"name": "项目设备"},
            "quantity": 1,
            "a1_unit_price": "100.00",
            "dealer_unit_price": "3800.00",
            "actual_factory_unit_price": "3600.00",
            "dealer_margin_rate": "0.0000",
            "bid_unit_price": "0.00",
            "classroom_type": "标准教室",
        })

        self.assertEqual(response.status_code, 201, response.content)
        version = Solution.objects.get(pk=json.loads(response.content)["data"]["id"])
        row = SolutionItem.objects.get(solution=version)
        self.assertEqual(row.bid_unit_price, Decimal("3600.00"))
        self.assertEqual(version.bid_adjusted_total, Decimal("3600.00"))

    def test_explicit_zero_pricing_override_is_preserved(self):
        response = self.save_version({
            "snapshot_json": {
                "name": "明确零价设备",
                "pricing_overrides": {"proposed_bid_unit_price": 0},
            },
            "quantity": 1,
            "a1_unit_price": "100.00",
            "dealer_unit_price": "3800.00",
            "actual_factory_unit_price": "3600.00",
            "dealer_margin_rate": "0.0000",
            "bid_unit_price": "0.00",
            "classroom_type": "标准教室",
        })

        self.assertEqual(response.status_code, 201, response.content)
        version = Solution.objects.get(pk=json.loads(response.content)["data"]["id"])
        row = SolutionItem.objects.get(solution=version)
        self.assertEqual(row.bid_unit_price, Decimal("0.00"))
        self.assertEqual(version.bid_adjusted_total, Decimal("0.00"))
