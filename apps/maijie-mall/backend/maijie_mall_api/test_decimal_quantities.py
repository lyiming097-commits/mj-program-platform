import json
from decimal import Decimal

from django.test import RequestFactory, TestCase

from .models import (
    AppUser,
    CartItem,
    Category,
    Opportunity,
    Product,
    Solution,
    SolutionItem,
)
from .views_catalog import cart_items
from .views_sales import _create_solution_version, _excel_quantity, solution_items


class DecimalProductQuantityTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.user = AppUser.objects.create(auth_user_id="decimal-quantity-user", name="小数数量用户")
        self.category = Category.objects.create(name="自制设备")
        self.product = Product.objects.create(
            name="小数数量产品",
            full_name="小数数量产品",
            model="DECIMAL-QTY-1",
            sku="DECIMAL-QTY-1",
            category=self.category,
            guide_price=100,
            dealer_price=100,
            a1_price=80,
            status="active",
        )
        self.opportunity = Opportunity.objects.create(
            name="小数数量项目",
            customer_name="客户",
            owner=self.user,
            order_type="产品销售",
        )
        self.solution = Solution.objects.create(
            opportunity=self.opportunity,
            name="小数数量方案",
            created_by=self.user,
            review_status="draft",
        )

    def request(self, method, path, payload):
        request_method = getattr(self.factory, method.lower())
        request = request_method(path, data=json.dumps(payload), content_type="application/json")
        request.auth_user_id = self.user.auth_user_id
        request.auth_user_name = self.user.name
        request.auth_actor_user_id = ""
        request.auth_actor_name = ""
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = True
        return request

    def test_cart_create_and_update_preserve_decimal_quantity(self):
        created = cart_items(self.request(
            "post",
            "/cart-items",
            {"product_id": self.product.id, "quantity": 1.125},
        ))
        self.assertEqual(created.status_code, 201)
        item = CartItem.objects.get(user=self.user, product=self.product)
        self.assertEqual(item.quantity, Decimal("1.125"))

        updated = cart_items(self.request(
            "put",
            f"/cart-items/{item.id}",
            {"quantity": 2.375},
        ), item.id)
        self.assertEqual(updated.status_code, 200)
        item.refresh_from_db()
        self.assertEqual(item.quantity, Decimal("2.375"))
        self.assertEqual(json.loads(updated.content)["data"]["quantity"], 2.375)

        rejected = cart_items(self.request(
            "put",
            f"/cart-items/{item.id}",
            {"quantity": 0},
        ), item.id)
        self.assertEqual(rejected.status_code, 422)
        item.refresh_from_db()
        self.assertEqual(item.quantity, Decimal("2.375"))

    def test_excel_quantity_parser_preserves_decimals(self):
        self.assertEqual(_excel_quantity("13.5"), 13.5)
        self.assertEqual(_excel_quantity("0.125"), 0.125)
        self.assertEqual(_excel_quantity("0"), 0)

    def test_solution_item_and_new_version_preserve_decimal_quantity(self):
        created = solution_items(self.request(
            "post",
            "/solution-items",
            {
                "solution_id": self.solution.id,
                "product_id": self.product.id,
                "quantity": 1.125,
            },
        ))
        self.assertEqual(created.status_code, 201)
        item = SolutionItem.objects.get(solution=self.solution)
        self.assertEqual(item.quantity, Decimal("1.125"))

        updated = solution_items(self.request(
            "put",
            f"/solution-items/{item.id}",
            {"quantity": 2.375},
        ), item.id)
        self.assertEqual(updated.status_code, 200)
        item.refresh_from_db()
        self.assertEqual(item.quantity, Decimal("2.375"))

        updated = solution_items(self.request(
            "put",
            f"/solution-items/{item.id}",
            {"quantity": 0},
        ), item.id)
        self.assertEqual(updated.status_code, 200)
        item.refresh_from_db()
        self.assertEqual(item.quantity, Decimal("0.000"))

        version = _create_solution_version(
            self.request("post", f"/solutions/{self.solution.id}/versions", {}),
            self.solution,
            {
                "name": self.solution.name,
                "change_description": "验证小数数量",
                "classroom_configs": {},
                "items": [{
                    "product_id": self.product.id,
                    "snapshot_json": {"name": self.product.name},
                    "quantity": 0,
                }],
            },
            self.user,
        )
        self.assertEqual(version.items.get().quantity, Decimal("0.000"))
