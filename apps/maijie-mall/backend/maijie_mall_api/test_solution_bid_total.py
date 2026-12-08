import json
from decimal import Decimal

from django.test import RequestFactory, TestCase

from .api_utils import current_user
from .models import Opportunity, Solution, SolutionItem
from .views_sales import solution_items, solutions


class SolutionBidTotalTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.user = current_user(self.request("get", "/auth/me"))
        self.opportunity = Opportunity.objects.create(
            name="中标金额测试商机",
            customer_name="测试客户",
            owner=self.user,
            created_by=self.user,
            order_type="项目销售",
        )
        self.solution = Solution.objects.create(
            opportunity=self.opportunity,
            name="允许金额差异的方案",
            created_by=self.user,
            review_status="draft",
            version_no=0,
        )
        self.item = SolutionItem.objects.create(
            solution=self.solution,
            snapshot_json={"name": "测试设备"},
            quantity=1,
            bid_unit_price="100.00",
            classroom_type="默认教室",
        )

    def request(self, method, path, payload=None):
        request_method = getattr(self.factory, method.lower())
        if method.lower() == "get":
            request = request_method(path, data=payload or {})
        else:
            request = request_method(
                path,
                data=json.dumps(payload or {}),
                content_type="application/json",
            )
        request.auth_user_id = "bid-total-user"
        request.auth_user_name = "中标金额测试用户"
        request.auth_actor_user_id = ""
        request.auth_actor_name = ""
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = True
        return request

    def test_bid_total_difference_does_not_block_solution_saves(self):
        updated_solution = solutions(
            self.request("put", f"/solutions/{self.solution.id}", {"bid_price": "150.00"}),
            solution_id=self.solution.id,
        )
        self.assertEqual(updated_solution.status_code, 200)
        self.solution.refresh_from_db()
        self.assertEqual(self.solution.bid_price, Decimal("150.00"))
        self.assertEqual(self.solution.bid_adjusted_total, Decimal("100.00"))

        updated_item = solution_items(
            self.request("put", f"/solution-items/{self.item.id}", {"bid_unit_price": "120.00"}),
            item_id=self.item.id,
        )
        self.assertEqual(updated_item.status_code, 200)
        self.solution.refresh_from_db()
        self.assertEqual(self.solution.bid_price, Decimal("150.00"))
        self.assertEqual(self.solution.bid_adjusted_total, Decimal("120.00"))

        saved_version = solutions(
            self.request("post", f"/solutions/{self.solution.id}/versions", {
                "name": self.solution.name,
                "change_description": "保留中标金额差异",
                "bid_price": "200.00",
                "classroom_configs": {},
                "quote_units": [],
                "items": [{
                    "lineage_key": str(self.item.lineage_key),
                    "snapshot_json": self.item.snapshot_json,
                    "quantity": 1,
                    "bid_unit_price": "120.00",
                    "classroom_type": "默认教室",
                }],
            }),
            solution_id=self.solution.id,
            action="versions",
        )
        self.assertEqual(saved_version.status_code, 201)
        version = Solution.objects.get(pk=json.loads(saved_version.content)["data"]["id"])
        self.assertEqual(version.bid_price, Decimal("200.00"))
        self.assertEqual(version.bid_adjusted_total, Decimal("120.00"))
