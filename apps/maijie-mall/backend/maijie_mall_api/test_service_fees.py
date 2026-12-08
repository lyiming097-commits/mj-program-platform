from decimal import Decimal

from django.test import TestCase

from .models import Category, Opportunity, Product, Solution, SolutionItem, AppUser
from .views_sales import _normalize_auxiliary_fees, _recalculate


class ProductServiceFeeCalculationTests(TestCase):
    def setUp(self):
        self.owner = AppUser.objects.create(auth_user_id="service-fee-owner", name="服务费测试用户")
        self.category = Category.objects.create(name="服务费测试分类")

    @staticmethod
    def _auxiliary(service_selections=None, *, installation_responsibility="solution", debugging_responsibility="customer"):
        items = [
            {"key": key, "enabled": True, "responsibility": "customer", "amount": 0}
            for key in ("freight", "unloading", "upstairs")
        ]
        items.extend([
            {"key": "installation", "enabled": True, "responsibility": installation_responsibility, "amount": 0},
            {"key": "debugging", "enabled": True, "responsibility": debugging_responsibility, "amount": 0},
        ])
        payload = {"items": items}
        if service_selections is not None:
            payload["serviceSelections"] = service_selections
        return payload

    def test_product_sales_service_fees_are_per_unit_and_split_by_responsibility(self):
        opportunity = Opportunity.objects.create(
            name="服务费产品销售项目",
            customer_name="服务费客户",
            owner=self.owner,
            order_type="产品销售",
        )
        solution = Solution.objects.create(
            opportunity=opportunity,
            name="服务费方案",
            auxiliary_fees={},
        )
        product = Product.objects.create(
            name="含服务费产品",
            category=self.category,
            has_installation_fee=True,
            installation_fee=Decimal("10.00"),
            has_debugging_fee=True,
            debugging_fee=Decimal("5.00"),
        )
        line = SolutionItem.objects.create(
            solution=solution,
            product=product,
            snapshot_json={
                "name": product.name,
                "has_installation_fee": True,
                "installation_fee": "10.00",
                "has_debugging_fee": True,
                "debugging_fee": "5.00",
            },
            quantity=3,
            a1_unit_price=Decimal("100.00"),
            dealer_unit_price=Decimal("150.00"),
            actual_factory_unit_price=Decimal("120.00"),
            bid_unit_price=Decimal("150.00"),
        )
        solution.auxiliary_fees = self._auxiliary({
            str(line.lineage_key): {
                "installation": {"selected": True, "unitAmount": 10, "productId": product.id},
                "debugging": {"selected": True, "unitAmount": 5, "productId": product.id},
            },
        })
        solution.save(update_fields=["auxiliary_fees"])

        _recalculate(solution)
        solution.refresh_from_db()
        installation = next(row for row in solution.auxiliary_fees["items"] if row["key"] == "installation")
        debugging = next(row for row in solution.auxiliary_fees["items"] if row["key"] == "debugging")

        self.assertEqual(installation["amount"], 30.0)
        self.assertEqual(debugging["amount"], 15.0)
        self.assertEqual(solution.total_cost, Decimal("330.00"))
        # Product sales totals use the salesperson quote (120 * 3) plus the
        # scheme-borne installation fee (10 * 3); the recommended dealer price
        # is not the displayed solution total.
        self.assertEqual(solution.total_amount, Decimal("390.00"))
        # Customer-borne debugging is displayed in the auxiliary summary but
        # does not inflate the scheme cost or its salesperson margin.
        self.assertEqual(solution.sales_margin_rate, Decimal("8.3333"))

    def test_unselected_service_fee_is_zero_and_project_sales_are_ignored(self):
        project_opportunity = Opportunity.objects.create(
            name="服务费项目销售项目",
            customer_name="服务费项目客户",
            owner=self.owner,
            order_type="项目销售",
        )
        project_solution = Solution.objects.create(
            opportunity=project_opportunity,
            name="项目方案",
            auxiliary_fees=self._auxiliary({
                "project-line": {
                    "installation": {"selected": True, "unitAmount": 99},
                    "debugging": {"selected": True, "unitAmount": 88},
                },
            }),
        )
        product = Product.objects.create(
            name="项目产品",
            category=self.category,
            has_installation_fee=True,
            installation_fee=Decimal("99.00"),
            has_debugging_fee=True,
            debugging_fee=Decimal("88.00"),
        )
        SolutionItem.objects.create(
            solution=project_solution,
            product=product,
            snapshot_json={"name": product.name},
            quantity=2,
            a1_unit_price=Decimal("40.00"),
            dealer_unit_price=Decimal("60.00"),
            actual_factory_unit_price=Decimal("50.00"),
            bid_unit_price=Decimal("60.00"),
            classroom_type="教室A",
        )

        _recalculate(project_solution)
        project_solution.refresh_from_db()
        self.assertEqual(project_solution.total_cost, Decimal("80.00"))
        self.assertEqual(project_solution.total_amount, Decimal("120.00"))
        self.assertEqual(project_solution.auxiliary_fees["items"][3]["amount"], 0)
        self.assertEqual(project_solution.auxiliary_fees["items"][4]["amount"], 0)

    def test_manual_service_amounts_are_discarded_without_product_fees(self):
        normalized = _normalize_auxiliary_fees({
            "items": [
                {"key": "installation", "enabled": True, "responsibility": "solution", "amount": 120},
                {"key": "debugging", "enabled": True, "responsibility": "customer", "amount": 80},
            ],
        })

        installation = next(row for row in normalized["items"] if row["key"] == "installation")
        debugging = next(row for row in normalized["items"] if row["key"] == "debugging")
        self.assertEqual(installation["amount"], 0)
        self.assertEqual(debugging["amount"], 0)
        self.assertNotIn("serviceSelections", normalized)

    def test_all_fees_are_derived_without_manual_amount_fallback(self):
        opportunity = Opportunity.objects.create(
            name="自动费用产品销售项目",
            customer_name="自动费用客户",
            owner=self.owner,
            order_type="产品销售",
        )
        product = Product.objects.create(
            name="自动费用产品",
            category=self.category,
            has_installation_fee=True,
            installation_fee=Decimal("10.00"),
            has_debugging_fee=True,
            debugging_fee=Decimal("5.00"),
        )
        solution = Solution.objects.create(
            opportunity=opportunity,
            name="自动费用方案",
            auxiliary_fees={
                "distanceKm": 10,
                "freightUnitPrice": 2,
                "pricing": {
                    "unloading": {"basis": "weight", "weightUnitPrice": 1},
                    "upstairs": {"basis": "volume", "volumeUnitPrice": 3, "floors": 2},
                },
                "items": [
                    {"key": key, "responsibility": "solution", "amount": 999}
                    for key in ("freight", "unloading", "upstairs", "installation", "debugging")
                ],
            },
        )
        SolutionItem.objects.create(
            solution=solution,
            product=product,
            snapshot_json={
                "name": product.name,
                "weight_kg": 10,
                "volume_m3": 2,
                "has_installation_fee": True,
                "installation_fee": 10,
                "has_debugging_fee": True,
                "debugging_fee": 5,
            },
            quantity=2,
            a1_unit_price=Decimal("100.00"),
            dealer_unit_price=Decimal("200.00"),
            actual_factory_unit_price=Decimal("200.00"),
            bid_unit_price=Decimal("200.00"),
        )

        _recalculate(solution)
        solution.refresh_from_db()
        amounts = {row["key"]: row["amount"] for row in solution.auxiliary_fees["items"]}

        self.assertEqual(amounts, {
            "freight": 80.0,
            "unloading": 20.0,
            "upstairs": 24.0,
            "installation": 20.0,
            "debugging": 10.0,
        })
        self.assertEqual(solution.total_cost, Decimal("354.00"))

    def test_missing_logistics_settings_zero_out_old_manual_amounts(self):
        opportunity = Opportunity.objects.create(
            name="未设置计价产品销售项目",
            customer_name="未设置计价客户",
            owner=self.owner,
            order_type="产品销售",
        )
        solution = Solution.objects.create(
            opportunity=opportunity,
            name="未设置计价方案",
            auxiliary_fees={
                "items": [
                    {"key": key, "responsibility": "solution", "amount": 999}
                    for key in ("freight", "unloading", "upstairs")
                ],
            },
        )
        SolutionItem.objects.create(
            solution=solution,
            snapshot_json={"name": "无计价产品", "weight_kg": 10, "volume_m3": 2},
            quantity=2,
            a1_unit_price=Decimal("100.00"),
            dealer_unit_price=Decimal("200.00"),
            actual_factory_unit_price=Decimal("200.00"),
            bid_unit_price=Decimal("200.00"),
        )

        _recalculate(solution)
        solution.refresh_from_db()
        amounts = {row["key"]: row["amount"] for row in solution.auxiliary_fees["items"]}

        self.assertEqual(amounts["freight"], 0)
        self.assertEqual(amounts["unloading"], 0)
        self.assertEqual(amounts["upstairs"], 0)
        self.assertEqual(solution.total_cost, Decimal("200.00"))
