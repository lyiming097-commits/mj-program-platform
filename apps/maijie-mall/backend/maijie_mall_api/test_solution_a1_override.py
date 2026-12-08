import json
from decimal import Decimal

from django.test import RequestFactory, TestCase

from .models import AppUser, Category, Opportunity, Product, Solution, SolutionItem
from .views_sales import solution_items, solutions


class SolutionA1OverrideTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.user = AppUser.objects.create(auth_user_id="a1-override-user", name="A1 方案测试用户")
        category = Category.objects.create(name="A1 方案测试分类")
        self.product = Product.objects.create(
            name="A1 方案测试产品",
            category=category,
            a1_price=Decimal("80.00"),
            cost_price=Decimal("70.00"),
            guide_price=Decimal("120.00"),
            status="active",
        )
        opportunity = Opportunity.objects.create(
            name="A1 方案测试项目",
            customer_name="测试客户",
            owner=self.user,
            created_by=self.user,
            order_type="产品销售",
        )
        self.solution = Solution.objects.create(
            opportunity=opportunity,
            name="A1 方案",
            created_by=self.user,
            review_status="draft",
            version_no=0,
        )
        self.item = SolutionItem.objects.create(
            solution=self.solution,
            product=self.product,
            snapshot_json={"name": self.product.name, "a1_price": 80, "cost_price": 70},
            quantity=1,
            cost_price=Decimal("70.00"),
            a1_unit_price=Decimal("80.00"),
            actual_factory_unit_price=Decimal("100.00"),
        )

    def request(self, method, path, payload):
        request = getattr(self.factory, method)(
            path,
            data=json.dumps(payload),
            content_type="application/json",
        )
        request.auth_user_id = self.user.auth_user_id
        request.auth_user_name = self.user.name
        request.auth_actor_user_id = ""
        request.auth_actor_name = ""
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = True
        return request

    def assert_product_prices_unchanged(self):
        self.product.refresh_from_db()
        self.assertEqual(self.product.a1_price, Decimal("80.00"))
        self.assertEqual(self.product.cost_price, Decimal("70.00"))

    def test_a1_override_stays_on_solution_item_and_saved_version(self):
        updated = solution_items(
            self.request(
                "put",
                f"/solution-items/{self.item.id}",
                {"a1_unit_price": "65.00"},
            ),
            item_id=self.item.id,
        )
        self.assertEqual(updated.status_code, 200, updated.content)
        self.item.refresh_from_db()
        self.assertEqual(self.item.a1_unit_price, Decimal("65.00"))
        self.assertEqual(self.item.cost_price, Decimal("70.00"))
        self.assert_product_prices_unchanged()

        saved = solutions(
            self.request(
                "post",
                f"/solutions/{self.solution.id}/versions",
                {
                    "name": self.solution.name,
                    "change_description": "调整当前方案 A1 单价",
                    "classroom_configs": {},
                    "quote_units": [],
                    "items": [{
                        "lineage_key": str(self.item.lineage_key),
                        "product_id": self.product.id,
                        "snapshot_json": self.item.snapshot_json,
                        "quantity": 1,
                        "cost_price": "70.00",
                        "a1_unit_price": "60.00",
                        "actual_factory_unit_price": "100.00",
                        "classroom_type": "默认教室",
                    }],
                },
            ),
            solution_id=self.solution.id,
            action="versions",
        )
        self.assertEqual(saved.status_code, 201, saved.content)
        version = Solution.objects.get(pk=json.loads(saved.content)["data"]["id"])
        version_item = version.items.get()
        self.assertEqual(version_item.a1_unit_price, Decimal("60.00"))
        self.assertEqual(version_item.cost_price, Decimal("70.00"))
        self.assert_product_prices_unchanged()
