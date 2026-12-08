import json
from decimal import Decimal
from unittest.mock import patch

from django.test import RequestFactory, TestCase

from .models import AppUser, Category, Opportunity, Product, Solution, SolutionItem
from .views_sales import _recalculate, crm_solution_products, opportunities, solutions


class CrmOwnProductA1TotalTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.owner = AppUser.objects.create(auth_user_id="crm-a1-owner", name="CRM A1 负责人")
        self.category = Category.objects.create(name="CRM A1 测试分类")

    def request(self, method, path, payload=None, *, admin=True):
        request_method = getattr(self.factory, method.lower())
        if method.lower() == "get":
            request = request_method(path, data=payload or {})
        else:
            request = request_method(path, data=json.dumps(payload or {}), content_type="application/json")
        request.auth_user_id = self.owner.auth_user_id
        request.auth_user_name = self.owner.name
        request.auth_actor_user_id = ""
        request.auth_actor_name = ""
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = admin
        return request

    @staticmethod
    def response_json(response):
        return json.loads(response.content.decode("utf-8"))

    def product(self, name, brand):
        return Product.objects.create(name=name, brand=brand, category=self.category)

    def test_product_sales_total_uses_self_owned_brands_and_decimal_quantities(self):
        opportunity = Opportunity.objects.create(
            source_opportunity_id="crm-own-a1-product",
            name="产品销售 A1 项目",
            customer_name="客户",
            owner=self.owner,
            order_type="产品销售",
        )
        solution = Solution.objects.create(
            opportunity=opportunity,
            name="产品销售方案",
            created_by=self.owner,
            review_status="approved",
            is_current=True,
        )
        rows = (
            (self.product("迈杰产品", "迈杰科技"), "1.500", "10.00"),
            (self.product("优学产品", "优学时代"), "2.000", "20.00"),
            (self.product("宝诺产品", "宝诺科技"), "2.000", "7.50"),
            (self.product("外购产品", "其他品牌"), "9.000", "100.00"),
        )
        for product, quantity, price in rows:
            SolutionItem.objects.create(
                solution=solution,
                product=product,
                snapshot_json={"name": product.name, "brand": product.brand},
                quantity=Decimal(quantity),
                a1_unit_price=Decimal(price),
                actual_factory_unit_price=Decimal(price),
                classroom_type="默认教室",
            )
        SolutionItem.objects.create(
            solution=solution,
            snapshot_json={"name": "定制产品", "brand": "定制"},
            quantity=Decimal("3.000"),
            cost_price=Decimal("5.00"),
            actual_factory_unit_price=Decimal("5.00"),
            classroom_type="默认教室",
        )

        _recalculate(solution)

        opportunity.refresh_from_db()
        self.assertEqual(opportunity.own_product_a1_total, Decimal("85.00"))

    @patch("maijie_mall_api.views_sales.sync_crm_opportunities")
    def test_project_sales_total_reaches_crm_summary_and_solution_api(self, sync_opportunities):
        opportunity = Opportunity.objects.create(
            source_opportunity_id="crm-own-a1-project",
            name="项目销售 A1 项目",
            customer_name="客户",
            owner=self.owner,
            order_type="项目销售",
        )
        solution = Solution.objects.create(
            opportunity=opportunity,
            name="项目销售方案",
            created_by=self.owner,
            review_status="approved",
            is_current=True,
            classroom_configs={"标准教室": {"count": 3}},
        )
        product = self.product("项目自有产品", "优学1")
        SolutionItem.objects.create(
            solution=solution,
            product=product,
            snapshot_json={"name": product.name, "brand": product.brand},
            quantity=Decimal("1.500"),
            a1_unit_price=Decimal("10.00"),
            actual_factory_unit_price=Decimal("20.00"),
            classroom_type="标准教室",
        )
        _recalculate(solution)
        sync_opportunities.return_value = [opportunity.id]

        summary_response = opportunities(self.request(
            "get", "/opportunities", {"view": "summary"}, admin=False,
        ))
        summary = self.response_json(summary_response)["data"]["items"][0]
        self.assertEqual(summary["own_product_a1_total"], 45.0)

        crm_response = crm_solution_products(
            self.request(
                "get",
                f"/integrations/crm/opportunities/{opportunity.source_opportunity_id}/solution-products",
            ),
            source_opportunity_id=opportunity.source_opportunity_id,
        )
        crm_data = self.response_json(crm_response)["data"]
        self.assertEqual(crm_data["own_product_a1_total"], 45.0)
        self.assertEqual(crm_data["opportunity"]["own_product_a1_total"], 45.0)
        self.assertEqual(crm_data["solution"]["own_product_a1_total"], 45.0)

    def test_crm_solution_api_uses_highest_value_linked_document_project(self):
        crm_opportunity = Opportunity.objects.create(
            source_opportunity_id="crm-linked-documents",
            name="CRM 商机",
            customer_name="客户",
            owner=self.owner,
            order_type="产品销售",
        )
        main_project = Opportunity.objects.create(
            name="DOC-001",
            customer_name="客户",
            owner=self.owner,
            order_type="产品销售",
            linked_crm_opportunity_id=crm_opportunity.source_opportunity_id,
            solution_amount=Decimal("395000.00"),
            own_product_a1_total=Decimal("120000.00"),
        )
        addition_project = Opportunity.objects.create(
            name="DOC-001-增加",
            customer_name="客户",
            owner=self.owner,
            order_type="产品销售",
            linked_crm_opportunity_id=crm_opportunity.source_opportunity_id,
            solution_amount=Decimal("0.00"),
            own_product_a1_total=Decimal("0.00"),
        )
        main_solution = Solution.objects.create(
            opportunity=main_project,
            name="DOC-001方案",
            review_status="approved",
            is_current=True,
            total_amount=Decimal("395000.00"),
        )
        Solution.objects.create(
            opportunity=addition_project,
            name="DOC-001-增加方案",
            review_status="approved",
            is_current=True,
            total_amount=Decimal("0.00"),
        )
        product = self.product("主单产品", "迈杰")
        SolutionItem.objects.create(
            solution=main_solution,
            product=product,
            snapshot_json={"name": product.name, "brand": product.brand},
            quantity=Decimal("7.000"),
            a1_unit_price=Decimal("10.00"),
            actual_factory_unit_price=Decimal("20.00"),
        )

        response = crm_solution_products(
            self.request(
                "get",
                f"/integrations/crm/opportunities/{crm_opportunity.source_opportunity_id}/solution-products",
                admin=True,
            ),
            source_opportunity_id=crm_opportunity.source_opportunity_id,
        )
        data = self.response_json(response)["data"]

        self.assertEqual(data["solution"]["id"], main_solution.id)
        self.assertEqual(data["solution"]["source_opportunity_id"], crm_opportunity.source_opportunity_id)
        self.assertEqual(len(data["products"]), 1)
        self.assertEqual(data["products"][0]["snapshot_json"]["name"], "主单产品")
        self.assertEqual(data["own_product_a1_total"], 120000.0)

    def test_crm_solution_api_resolves_a_known_import_duplicate_to_the_original_project(self):
        original = Opportunity.objects.create(
            source_opportunity_id="opp-original-existing",
            name="原 CRM 项目",
            customer_name="原 CRM 客户",
            owner=self.owner,
            order_type="项目销售",
        )
        Opportunity.objects.create(
            source_opportunity_id="opp-import-final-duplicate",
            name=original.name,
            customer_name=original.customer_name,
            owner=self.owner,
            order_type="项目销售",
            is_deleted=True,
        )
        solution = Solution.objects.create(
            opportunity=original,
            name="原项目方案",
            review_status="approved",
            is_current=True,
            total_amount=Decimal("268000.00"),
        )

        response = crm_solution_products(
            self.request(
                "get",
                "/integrations/crm/opportunities/opp-import-final-duplicate/solution-products",
            ),
            source_opportunity_id="opp-import-final-duplicate",
        )
        data = self.response_json(response)["data"]

        self.assertEqual(response.status_code, 200)
        self.assertEqual(data["opportunity"]["id"], original.id)
        self.assertEqual(data["solution"]["id"], solution.id)
        self.assertEqual(data["solution"]["source_opportunity_id"], "opp-import-final-duplicate")
        self.assertIn(f"/opportunity/{original.id}/solution/{solution.id}", data["project_detail_url"])

    def test_crm_solution_api_does_not_guess_between_import_duplicate_candidates(self):
        for suffix in ("one", "two"):
            Opportunity.objects.create(
                source_opportunity_id=f"opp-original-{suffix}",
                name="重名 CRM 项目",
                customer_name="同一客户",
                owner=self.owner,
                order_type="项目销售",
            )
        Opportunity.objects.create(
            source_opportunity_id="opp-import-final-ambiguous",
            name="重名 CRM 项目",
            customer_name="同一客户",
            owner=self.owner,
            order_type="项目销售",
            is_deleted=True,
        )

        response = crm_solution_products(
            self.request(
                "get",
                "/integrations/crm/opportunities/opp-import-final-ambiguous/solution-products",
            ),
            source_opportunity_id="opp-import-final-ambiguous",
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.response_json(response)["message"], "对应的商城项目不存在")

    def test_deleting_only_solution_clears_projected_totals(self):
        opportunity = Opportunity.objects.create(
            name="待删除方案项目",
            customer_name="客户",
            owner=self.owner,
            order_type="产品销售",
            solution_amount=Decimal("100.00"),
            own_product_a1_total=Decimal("60.00"),
        )
        solution = Solution.objects.create(
            opportunity=opportunity,
            name="待删除方案",
            created_by=self.owner,
            review_status="approved",
            is_current=True,
        )

        response = solutions(self.request("delete", f"/solutions/{solution.id}"), solution.id)

        self.assertEqual(response.status_code, 200, response.content)
        opportunity.refresh_from_db()
        self.assertIsNone(opportunity.solution_amount)
        self.assertIsNone(opportunity.own_product_a1_total)
