import json
from decimal import Decimal
from unittest.mock import patch

from django.test import RequestFactory, TestCase, override_settings

from .models import AppUser, Category, Opportunity, Product, Solution, SolutionItem
from .views_internal import internal_crm_opportunity_amounts, internal_crm_solution_products
from .views_sales import _recalculate


@override_settings(MALL_PUBLIC_BASE_URL="https://example.test/maijie-mall")
class InternalCrmOpportunityAmountsTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.owner = AppUser.objects.create(auth_user_id="crm-amount-owner", name="金额负责人")
        self.category = Category.objects.create(name="金额测试分类")
        Opportunity.objects.create(
            source_opportunity_id="crm-1",
            name="测试项目一",
            customer_name="测试客户",
            solution_amount=Decimal("1234.50"),
            own_product_a1_total=Decimal("800.25"),
        )
        Opportunity.objects.create(
            source_opportunity_id="crm-2",
            name="测试项目二",
            customer_name="测试客户",
            solution_amount=None,
            own_product_a1_total=None,
        )

    @staticmethod
    def legacy_amount_row(source_id, quote_total, own_a1_total, project_id):
        return {
            "sourceOpportunityId": source_id,
            "projectDetailUrl": f"https://example.test/maijie-mall/#/opportunity/{project_id}/solution",
            "orderType": None,
            "breakdownComplete": False,
            "expectedOrderTotal": quote_total,
            "salespersonQuoteTotal": quote_total,
            "ownProductAmount": None,
            "cooperativeProductAmount": None,
            "a1Total": None,
            "a0Total": None,
            "bomTotal": None,
            "auxiliaryFeeApplicable": None,
            "auxiliaryFeeTotal": None,
            "grossProfit": None,
            "grossMarginRate": None,
            "hasPricingAnomaly": False,
            "pricingAnomalyCodes": [],
            "pricingAnomalyReasons": [],
            "pricingAnomalyReviews": [],
            "ownProductA1Total": own_a1_total,
        }

    def product(self, name, brand, **values):
        return Product.objects.create(
            name=name,
            brand=brand,
            category=self.category,
            **values,
        )

    def solution_products_request(self, opportunity_ids):
        return self.factory.post(
            "/api/internal/maijie-mall/v1/crm-solution-products",
            data=json.dumps({"opportunityIds": opportunity_ids}),
            content_type="application/json",
        )

    @override_settings(MALL_PUBLIC_BASE_URL="https://example.test/maijie-mall")
    @patch("maijie_mall_api.views_internal.validate_internal_service_request")
    def test_solution_products_returns_project_entry_before_solution_exists(self, validate_service):
        validate_service.return_value = {
            "ok": True,
            "serviceName": "crm-backend",
            "appId": "crm",
        }
        opportunity = Opportunity.objects.get(source_opportunity_id="crm-2")
        Opportunity.objects.create(
            linked_crm_opportunity_id="crm-2",
            name="关联订单项目",
            customer_name="测试客户",
        )

        response = internal_crm_solution_products(
            self.solution_products_request([opportunity.source_opportunity_id]),
        )
        row = json.loads(response.content)["data"]["items"][0]

        self.assertIsNone(row["solution"])
        self.assertEqual(row["products"], [])
        self.assertEqual(
            row["projectDetailUrl"],
            f"https://example.test/maijie-mall/#/opportunity/{opportunity.id}/solution",
        )

    @override_settings(MALL_PUBLIC_BASE_URL="https://example.test/maijie-mall")
    @patch("maijie_mall_api.views_internal.validate_internal_service_request")
    def test_solution_products_keeps_approved_solution_entry(self, validate_service):
        validate_service.return_value = {
            "ok": True,
            "serviceName": "crm-backend",
            "appId": "crm",
        }
        opportunity = Opportunity.objects.get(source_opportunity_id="crm-1")
        solution = Solution.objects.create(
            opportunity=opportunity,
            name="已审核方案",
            review_status="approved",
            is_current=True,
        )

        response = internal_crm_solution_products(
            self.solution_products_request([opportunity.source_opportunity_id]),
        )
        row = json.loads(response.content)["data"]["items"][0]

        self.assertEqual(row["solution"]["id"], solution.id)
        self.assertEqual(
            row["projectDetailUrl"],
            f"https://example.test/maijie-mall/#/opportunity/{opportunity.id}/solution/{solution.id}",
        )

    @override_settings(MALL_PUBLIC_BASE_URL="https://example.test/maijie-mall")
    @patch("maijie_mall_api.views_internal.validate_internal_service_request")
    def test_solution_products_omits_unsynced_crm_project(self, validate_service):
        validate_service.return_value = {
            "ok": True,
            "serviceName": "crm-backend",
            "appId": "crm",
        }

        response = internal_crm_solution_products(
            self.solution_products_request(["crm-new-project"]),
        )

        self.assertEqual(json.loads(response.content)["data"]["items"], [])

    @patch("maijie_mall_api.views_internal.validate_internal_service_request")
    def test_returns_current_solution_amounts_in_requested_order(self, validate_service):
        validate_service.return_value = {
            "ok": True,
            "serviceName": "crm-backend",
            "appId": "crm",
        }
        request = self.factory.post(
            "/api/internal/maijie-mall/v1/crm-opportunity-amounts",
            data=json.dumps({"opportunityIds": ["crm-2", "missing", "crm-1", "crm-1"]}),
            content_type="application/json",
            HTTP_X_REQUEST_ID="crm-amounts-test",
        )

        response = internal_crm_opportunity_amounts(request)
        payload = json.loads(response.content)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["data"]["items"], [
            self.legacy_amount_row("crm-2", None, None, Opportunity.objects.get(source_opportunity_id="crm-2").pk),
            self.legacy_amount_row("crm-1", 1234.5, 800.25, Opportunity.objects.get(source_opportunity_id="crm-1").pk),
        ])
        validate_service.assert_called_once_with(
            request,
            allowed_services=("crm-backend",),
        )

    @patch("maijie_mall_api.views_internal.validate_internal_service_request")
    def test_aggregates_document_projects_linked_to_the_same_crm_opportunity(self, validate_service):
        validate_service.return_value = {
            "ok": True,
            "serviceName": "crm-backend",
            "appId": "crm",
        }
        Opportunity.objects.filter(source_opportunity_id="crm-1").update(
            solution_amount=None,
            own_product_a1_total=None,
        )
        Opportunity.objects.create(
            name="DOC-001",
            customer_name="订单客户",
            linked_crm_opportunity_id="crm-1",
            solution_amount=Decimal("395000.00"),
            own_product_a1_total=Decimal("120000.00"),
        )
        Opportunity.objects.create(
            name="DOC-001-增加",
            customer_name="订单客户",
            linked_crm_opportunity_id="crm-1",
            solution_amount=Decimal("500.00"),
            own_product_a1_total=Decimal("100.00"),
        )
        request = self.factory.post(
            "/api/internal/maijie-mall/v1/crm-opportunity-amounts",
            data=json.dumps({"opportunityIds": ["crm-1"]}),
            content_type="application/json",
        )

        response = internal_crm_opportunity_amounts(request)

        self.assertEqual(json.loads(response.content)["data"]["items"], [
            self.legacy_amount_row("crm-1", 395500.0, 120100.0, Opportunity.objects.get(source_opportunity_id="crm-1").pk),
        ])

    @patch("maijie_mall_api.views_internal.validate_internal_service_request")
    def test_resolves_import_duplicate_id_to_original_project_amounts(self, validate_service):
        validate_service.return_value = {
            "ok": True,
            "serviceName": "crm-backend",
            "appId": "crm",
        }
        Opportunity.objects.create(
            source_opportunity_id="opp-original-existing",
            name="原 CRM 项目",
            customer_name="原 CRM 客户",
            solution_amount=Decimal("268000.00"),
            own_product_a1_total=Decimal("120000.00"),
        )
        Opportunity.objects.create(
            source_opportunity_id="opp-import-final-duplicate",
            name="原 CRM 项目",
            customer_name="原 CRM 客户",
            is_deleted=True,
        )
        request = self.factory.post(
            "/api/internal/maijie-mall/v1/crm-opportunity-amounts",
            data=json.dumps({"opportunityIds": ["opp-import-final-duplicate"]}),
            content_type="application/json",
        )

        response = internal_crm_opportunity_amounts(request)

        self.assertEqual(json.loads(response.content)["data"]["items"], [
            self.legacy_amount_row("opp-import-final-duplicate", 268000.0, 120000.0, Opportunity.objects.get(source_opportunity_id="opp-original-existing").pk),
        ])

    @patch("maijie_mall_api.views_internal.validate_internal_service_request")
    def test_product_sales_returns_quote_ownership_cost_and_profit_breakdown(self, validate_service):
        validate_service.return_value = {
            "ok": True,
            "serviceName": "crm-backend",
            "appId": "crm",
        }
        opportunity = Opportunity.objects.create(
            source_opportunity_id="crm-product-breakdown",
            name="产品销售金额拆分",
            customer_name="测试客户",
            owner=self.owner,
            order_type="产品销售",
        )
        solution = Solution.objects.create(
            opportunity=opportunity,
            name="产品销售方案",
            review_status="approved",
            is_current=True,
            auxiliary_fees={
                "items": [
                    {"key": "installation", "responsibility": "solution"},
                ],
            },
        )
        own_product = self.product(
            "自有产品",
            "迈杰科技",
            has_installation_fee=True,
            installation_fee=Decimal("5.00"),
        )
        cooperative_product = self.product(
            "合作产品",
            "合作品牌",
            has_installation_fee=True,
            installation_fee=Decimal("7.00"),
        )
        SolutionItem.objects.create(
            solution=solution,
            product=own_product,
            snapshot_json={"name": own_product.name, "brand": own_product.brand},
            quantity=Decimal("2"),
            a1_unit_price=Decimal("30.00"),
            actual_factory_unit_price=Decimal("50.00"),
        )
        SolutionItem.objects.create(
            solution=solution,
            product=cooperative_product,
            snapshot_json={"name": cooperative_product.name, "brand": cooperative_product.brand},
            quantity=Decimal("3"),
            a1_unit_price=Decimal("10.00"),
            actual_factory_unit_price=Decimal("20.00"),
        )
        _recalculate(solution)
        request = self.factory.post(
            "/api/internal/maijie-mall/v1/crm-opportunity-amounts",
            data=json.dumps({"opportunityIds": [opportunity.source_opportunity_id]}),
            content_type="application/json",
        )

        response = internal_crm_opportunity_amounts(request)
        row = json.loads(response.content)["data"]["items"][0]

        self.assertEqual(row, {
            "sourceOpportunityId": opportunity.source_opportunity_id,
            "projectDetailUrl": f"https://example.test/maijie-mall/#/opportunity/{opportunity.id}/solution/{solution.id}",
            "orderType": "产品销售",
            "breakdownComplete": True,
            "expectedOrderTotal": 160.0,
            "salespersonQuoteTotal": 160.0,
            "ownProductAmount": 100.0,
            "cooperativeProductAmount": 60.0,
            "a1Total": 90.0,
            "a0Total": 0.0,
            "bomTotal": 0.0,
            "auxiliaryFeeApplicable": True,
            "auxiliaryFeeTotal": 31.0,
            "grossProfit": 39.0,
            "grossMarginRate": 24.375,
            "hasPricingAnomaly": True,
            "pricingAnomalyCodes": ["GROSS_MARGIN_ABNORMAL"],
            "pricingAnomalyReasons": ["毛利异常"],
            "pricingAnomalyReviews": [],
            "ownProductA1Total": 60.0,
        })

    @patch("maijie_mall_api.views_internal.validate_internal_service_request")
    def test_project_sales_uses_classroom_count_without_auxiliary_fee(self, validate_service):
        validate_service.return_value = {
            "ok": True,
            "serviceName": "crm-backend",
            "appId": "crm",
        }
        opportunity = Opportunity.objects.create(
            source_opportunity_id="crm-project-breakdown",
            name="项目销售金额拆分",
            customer_name="测试客户",
            owner=self.owner,
            order_type="项目销售",
        )
        solution = Solution.objects.create(
            opportunity=opportunity,
            name="项目销售方案",
            review_status="approved",
            is_current=True,
            classroom_configs={"标准教室": {"count": 2}},
            auxiliary_fees={
                "items": [
                    {"key": "installation", "responsibility": "solution", "amount": 999},
                ],
            },
        )
        own_product = self.product("项目自有产品", "宝诺教育")
        cooperative_product = self.product("项目合作产品", "其他品牌")
        SolutionItem.objects.create(
            solution=solution,
            product=own_product,
            snapshot_json={"name": own_product.name, "brand": own_product.brand},
            quantity=Decimal("1"),
            a1_unit_price=Decimal("30.00"),
            actual_factory_unit_price=Decimal("50.00"),
            classroom_type="标准教室",
        )
        SolutionItem.objects.create(
            solution=solution,
            product=cooperative_product,
            snapshot_json={"name": cooperative_product.name, "brand": cooperative_product.brand},
            quantity=Decimal("3"),
            a1_unit_price=Decimal("10.00"),
            actual_factory_unit_price=Decimal("20.00"),
            classroom_type="标准教室",
        )
        _recalculate(solution)
        request = self.factory.post(
            "/api/internal/maijie-mall/v1/crm-opportunity-amounts",
            data=json.dumps({"opportunityIds": [opportunity.source_opportunity_id]}),
            content_type="application/json",
        )

        response = internal_crm_opportunity_amounts(request)
        row = json.loads(response.content)["data"]["items"][0]

        self.assertEqual(row["expectedOrderTotal"], 220.0)
        self.assertEqual(row["ownProductAmount"], 100.0)
        self.assertEqual(row["cooperativeProductAmount"], 120.0)
        self.assertEqual(row["a1Total"], 120.0)
        self.assertTrue(row["auxiliaryFeeApplicable"])
        self.assertEqual(row["auxiliaryFeeTotal"], 0.0)
        self.assertEqual(row["grossProfit"], 100.0)
        self.assertEqual(row["grossMarginRate"], 45.4545)

    @patch("maijie_mall_api.views_internal.validate_internal_service_request")
    def test_aggregates_current_solution_breakdowns_for_linked_projects(self, validate_service):
        validate_service.return_value = {
            "ok": True,
            "serviceName": "crm-backend",
            "appId": "crm",
        }
        own_product = self.product("关联自有产品", "优学时代")
        cooperative_product = self.product("关联合作产品", "合作品牌")
        linked_rows = []
        for index in range(2):
            opportunity = Opportunity.objects.create(
                linked_crm_opportunity_id="crm-linked-breakdown",
                name=f"关联商城单据-{index + 1}",
                customer_name="关联客户",
                owner=self.owner,
                order_type="产品销售",
            )
            solution = Solution.objects.create(
                opportunity=opportunity,
                name=f"关联方案-{index + 1}",
                review_status="approved",
                is_current=True,
            )
            linked_rows.append(solution)

        SolutionItem.objects.create(
            solution=linked_rows[0],
            product=own_product,
            snapshot_json={"name": own_product.name, "brand": own_product.brand},
            quantity=Decimal("2"),
            a1_unit_price=Decimal("30.00"),
            actual_factory_unit_price=Decimal("50.00"),
        )
        SolutionItem.objects.create(
            solution=linked_rows[1],
            product=cooperative_product,
            snapshot_json={
                "name": cooperative_product.name,
                "brand": cooperative_product.brand,
            },
            quantity=Decimal("3"),
            a1_unit_price=Decimal("10.00"),
            actual_factory_unit_price=Decimal("20.00"),
        )
        for solution in linked_rows:
            _recalculate(solution)

        request = self.factory.post(
            "/api/internal/maijie-mall/v1/crm-opportunity-amounts",
            data=json.dumps({"opportunityIds": ["crm-linked-breakdown"]}),
            content_type="application/json",
        )

        response = internal_crm_opportunity_amounts(request)

        self.assertEqual(json.loads(response.content)["data"]["items"], [{
            "sourceOpportunityId": "crm-linked-breakdown",
            "projectDetailUrl": f"https://example.test/maijie-mall/#/opportunity/{linked_rows[0].opportunity_id}/solution/{linked_rows[0].id}",
            "orderType": "产品销售",
            "breakdownComplete": True,
            "expectedOrderTotal": 160.0,
            "salespersonQuoteTotal": 160.0,
            "ownProductAmount": 100.0,
            "cooperativeProductAmount": 60.0,
            "a1Total": 90.0,
            "a0Total": 0.0,
            "bomTotal": 0.0,
            "auxiliaryFeeApplicable": True,
            "auxiliaryFeeTotal": 0.0,
            "grossProfit": 70.0,
            "grossMarginRate": 43.75,
            "hasPricingAnomaly": True,
            "pricingAnomalyCodes": ["GROSS_MARGIN_ABNORMAL"],
            "pricingAnomalyReasons": ["毛利异常"],
            "pricingAnomalyReviews": [],
            "ownProductA1Total": 60.0,
        }])

    @patch("maijie_mall_api.views_internal.validate_internal_service_request")
    def test_returns_pricing_anomaly_codes_and_reasons(self, validate_service):
        validate_service.return_value = {
            "ok": True,
            "serviceName": "crm-backend",
            "appId": "crm",
        }
        opportunity = Opportunity.objects.create(
            source_opportunity_id="crm-pricing-anomalies",
            name="价格异常项目",
            customer_name="测试客户",
            owner=self.owner,
            order_type="产品销售",
        )
        solution = Solution.objects.create(
            opportunity=opportunity,
            name="价格异常方案",
            review_status="approved",
            is_current=True,
        )
        product = self.product("正常匹配商品", "迈杰")
        SolutionItem.objects.create(
            solution=solution,
            product=product,
            snapshot_json={"name": "A1缺失商品"},
            quantity=Decimal("1"),
            a1_unit_price=None,
            actual_factory_unit_price=Decimal("100.00"),
        )
        SolutionItem.objects.create(
            solution=solution,
            snapshot_json={
                "name": "待匹配商品",
                "import_source": "excel",
                "import_unmatched": True,
                "import_match_status": "unmatched",
            },
            quantity=Decimal("1"),
            a1_unit_price=Decimal("80.00"),
            actual_factory_unit_price=Decimal("100.00"),
        )
        SolutionItem.objects.create(
            solution=solution,
            product=product,
            snapshot_json={"name": "40%毛利商品"},
            quantity=Decimal("1"),
            a1_unit_price=Decimal("60.00"),
            actual_factory_unit_price=Decimal("100.00"),
        )
        SolutionItem.objects.create(
            solution=solution,
            product=product,
            snapshot_json={"name": "正常毛利商品"},
            quantity=Decimal("1"),
            a1_unit_price=Decimal("71.00"),
            actual_factory_unit_price=Decimal("100.00"),
        )

        request = self.factory.post(
            "/api/internal/maijie-mall/v1/crm-opportunity-amounts",
            data=json.dumps({"opportunityIds": [opportunity.source_opportunity_id]}),
            content_type="application/json",
        )
        response = internal_crm_opportunity_amounts(request)
        row = json.loads(response.content)["data"]["items"][0]

        self.assertTrue(row["hasPricingAnomaly"])
        self.assertEqual(row["pricingAnomalyCodes"], [
            "A1_MISSING",
            "PRODUCT_UNMATCHED",
        ])
        self.assertEqual(row["pricingAnomalyReasons"], [
            "A1缺失",
            "商品未匹配",
        ])

    @patch("maijie_mall_api.views_internal.validate_internal_service_request")
    def test_rejects_oversized_batches(self, validate_service):
        validate_service.return_value = {
            "ok": True,
            "serviceName": "crm-backend",
            "appId": "crm",
        }
        request = self.factory.post(
            "/api/internal/maijie-mall/v1/crm-opportunity-amounts",
            data=json.dumps({"opportunityIds": [f"crm-{index}" for index in range(501)]}),
            content_type="application/json",
        )

        response = internal_crm_opportunity_amounts(request)
        payload = json.loads(response.content)

        self.assertEqual(response.status_code, 422)
        self.assertEqual(payload["code"], "TOO_MANY_OPPORTUNITY_IDS")

    def test_internal_route_requires_service_credentials(self):
        response = self.client.post(
            "/api/internal/maijie-mall/v1/crm-opportunity-amounts",
            data=json.dumps({"opportunityIds": ["crm-1"]}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(json.loads(response.content)["code"], "MISSING_INTERNAL_CREDENTIALS")
