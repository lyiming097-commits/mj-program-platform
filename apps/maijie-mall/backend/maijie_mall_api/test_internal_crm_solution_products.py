import json
from decimal import Decimal
from unittest.mock import patch

from django.db import connection
from django.test import RequestFactory, TestCase, override_settings
from django.test.utils import CaptureQueriesContext

from .models import AppUser, Category, Opportunity, Product, ProductAttribute, ProductCatalog, ProductMedia, Solution, SolutionItem
from .views_internal import internal_crm_solution_products


@override_settings(MALL_PUBLIC_BASE_URL="https://example.test/maijie-mall")
class InternalCrmSolutionProductsTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.owner = AppUser.objects.create(auth_user_id="solution-owner", name="方案负责人")
        self.category = Category.objects.create(name="方案产品分类")

    def request(self, opportunity_ids, *, include_all_current_solutions=False):
        return self.factory.post(
            "/api/internal/maijie-mall/v1/crm-solution-products",
            data=json.dumps({
                "opportunityIds": opportunity_ids,
                "includeAllCurrentSolutions": include_all_current_solutions,
            }),
            content_type="application/json",
            HTTP_X_REQUEST_ID="solution-products-test",
        )

    @patch("maijie_mall_api.views_internal.validate_internal_service_request")
    def test_returns_only_approved_solution_with_effective_classroom_quantities(self, validate_service):
        validate_service.return_value = {
            "ok": True,
            "serviceName": "crm-backend",
            "appId": "crm",
        }
        opportunity = Opportunity.objects.create(
            source_opportunity_id="crm-solution-1",
            name="智慧教室项目",
            customer_name="测试学校",
            owner=self.owner,
            order_type="项目销售",
        )
        approved = Solution.objects.create(
            opportunity=opportunity,
            name="已审核方案",
            review_status="approved",
            is_current=True,
            classroom_configs={"标准教室": {"count": 3}},
            total_amount=Decimal("100.00"),
        )
        draft = Solution.objects.create(
            opportunity=opportunity,
            name="未审核方案",
            review_status="draft",
            is_current=True,
            total_amount=Decimal("999999.00"),
        )
        product = Product.objects.create(
            product_archive_id=501,
            name="智慧终端",
            category=self.category,
            brand="迈杰",
            model="MJ-501",
            unit="台",
            status="active",
        )
        official_item = SolutionItem.objects.create(
            solution=approved,
            product=product,
            snapshot_json={"name": product.name, "unit": product.unit},
            quantity=Decimal("1.500"),
            actual_factory_unit_price=Decimal("1200.00"),
            classroom_type="标准教室",
        )
        temporary_item = SolutionItem.objects.create(
            solution=approved,
            product=None,
            snapshot_json={
                "name": "临时定制产品",
                "model": "CUSTOM-01",
                "unit": "套",
            },
            quantity=Decimal("0.500"),
            dealer_unit_price=Decimal("800.00"),
            classroom_type="标准教室",
        )
        SolutionItem.objects.create(
            solution=draft,
            product=product,
            snapshot_json={"name": "不应返回"},
            quantity=Decimal("99.000"),
        )

        request = self.request(["crm-solution-1", "missing", "crm-solution-1"])
        response = internal_crm_solution_products(request)
        payload = json.loads(response.content)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(payload["data"]["items"]), 1)
        row = payload["data"]["items"][0]
        self.assertEqual(row["sourceOpportunityId"], "crm-solution-1")
        self.assertEqual(row["solution"]["id"], approved.id)
        self.assertEqual(row["projectDetailUrl"], f"https://example.test/maijie-mall/#/opportunity/{opportunity.id}/solution/{approved.id}")
        products = {item["id"]: item for item in row["products"]}
        self.assertEqual(products[official_item.id]["effective_quantity"], 4.5)
        self.assertEqual(products[official_item.id]["classroom_count"], 3)
        self.assertEqual(products[official_item.id]["quote_unit_price"], 1200.0)
        self.assertEqual(products[official_item.id]["quote_amount"], 5400.0)
        self.assertEqual(products[official_item.id]["product_ownership"], "自有")
        self.assertEqual(products[official_item.id]["category_path"], ["方案产品分类"])
        self.assertEqual(products[official_item.id]["product_domain"], "方案产品分类")
        self.assertEqual(products[temporary_item.id]["effective_quantity"], 1.5)
        self.assertIsNone(products[temporary_item.id]["product"])
        self.assertNotIn("不应返回", [item["product_name"] for item in row["products"]])
        validate_service.assert_called_once_with(request, allowed_services=("crm-backend",))

    @patch("maijie_mall_api.views_internal.validate_internal_service_request")
    def test_matched_opportunity_without_approved_solution_returns_empty_products(self, validate_service):
        validate_service.return_value = {
            "ok": True,
            "serviceName": "crm-backend",
            "appId": "crm",
        }
        opportunity = Opportunity.objects.create(
            source_opportunity_id="crm-no-approved-solution",
            name="待审核方案项目",
            customer_name="测试学校",
            owner=self.owner,
        )
        Solution.objects.create(
            opportunity=opportunity,
            name="待审核方案",
            review_status="pending",
            is_current=True,
        )

        response = internal_crm_solution_products(
            self.request(["crm-no-approved-solution"])
        )
        row = json.loads(response.content)["data"]["items"][0]

        self.assertIsNone(row["solution"])
        self.assertEqual(row["products"], [])

    @patch("maijie_mall_api.views_internal.validate_internal_service_request")
    def test_full_statistics_mode_returns_every_current_approved_solution(self, validate_service):
        validate_service.return_value = {
            "ok": True,
            "serviceName": "crm-backend",
            "appId": "crm",
        }
        opportunity = Opportunity.objects.create(
            source_opportunity_id="crm-multiple-current-solutions",
            name="多方案项目",
            customer_name="测试学校",
            owner=self.owner,
            order_type="产品销售",
        )
        product = Product.objects.create(
            product_archive_id=601,
            name="统计产品",
            category=self.category,
            brand="迈杰",
            status="active",
        )
        current_solutions = [
            Solution.objects.create(
                opportunity=opportunity,
                name=f"当前方案{index}",
                review_status="approved",
                is_current=True,
                total_amount=Decimal(str(index * 1000)),
            )
            for index in (1, 2)
        ]
        historical = Solution.objects.create(
            opportunity=opportunity,
            name="历史方案",
            review_status="approved",
            is_current=False,
            total_amount=Decimal("9999"),
        )
        for index, solution in enumerate([*current_solutions, historical], start=1):
            SolutionItem.objects.create(
                solution=solution,
                product=product,
                snapshot_json={"name": product.name, "brand": product.brand},
                quantity=Decimal(str(index)),
                actual_factory_unit_price=Decimal("100"),
            )

        response = internal_crm_solution_products(self.request(
            ["crm-multiple-current-solutions"],
            include_all_current_solutions=True,
        ))
        row = json.loads(response.content)["data"]["items"][0]

        self.assertEqual({item["id"] for item in row["solutions"]}, {item.id for item in current_solutions})
        self.assertEqual(
            {item["solution_name"] for item in row["products"]},
            {"当前方案1", "当前方案2"},
        )
        self.assertNotIn("历史方案", {item["solution_name"] for item in row["products"]})

    @patch("maijie_mall_api.views_internal.validate_internal_service_request")
    def test_bulk_product_queries_stay_bounded_and_preserve_database_order(self, validate_service):
        parent = Category.objects.create(name="中层分类", parent=self.category)
        leaf = Category.objects.create(name="末级分类", parent=parent)
        catalog = ProductCatalog.objects.create(name="商城目录", code="bulk-test")
        ids, expected = [], {}
        for index in range(6):
            opportunity = Opportunity.objects.create(
                source_opportunity_id=f"crm-bulk-{index}", name=f"项目{index}",
                customer_name="客户", owner=self.owner, order_type="项目销售",
            )
            previous = Solution.objects.create(
                opportunity=opportunity, name="历史版本", version_no=1,
                review_status="approved", created_by=self.owner,
            )
            solution = Solution.objects.create(
                opportunity=opportunity, name="当前版本", version_no=2,
                repository_id=previous.repository_id, base_version=previous,
                is_current=True, review_status="approved", created_by=self.owner,
                submitted_by=self.owner, reviewed_by=self.owner,
                classroom_configs={"一号": {"count": 3}, "二号": {"count": 2}},
            )
            product = Product.objects.create(
                name=f"设备{index}", category=leaf, mall_catalog=catalog, brand="迈杰",
            )
            ProductMedia.objects.create(product=product, type="image", url="/test.png")
            ProductAttribute.objects.create(product=product, attr_key="颜色", attr_value="白色")
            for classroom, order in [("二号", 0), ("一号", 2), ("一号", 1), ("一号", 1)]:
                SolutionItem.objects.create(
                    solution=solution, product=product, snapshot_json={},
                    classroom_type=classroom, sort_order=order,
                    quantity=Decimal("1.5"), actual_factory_unit_price=Decimal("100"),
                )
            ids.append(opportunity.source_opportunity_id)
            expected[ids[-1]] = list(solution.items.order_by(
                "classroom_type", "sort_order", "id",
            ).values_list("id", flat=True))

        for all_current in (False, True):
            with self.subTest(all_current=all_current):
                counts = []
                for requested in (ids[:1], ids):
                    with CaptureQueriesContext(connection) as queries:
                        response = internal_crm_solution_products(self.request(
                            requested, include_all_current_solutions=all_current,
                        ))
                    self.assertEqual(response.status_code, 200)
                    counts.append(len(queries))
                    for row in json.loads(response.content)["data"]["items"]:
                        self.assertEqual([item["id"] for item in row["products"]], expected[row["sourceOpportunityId"]])
                        self.assertEqual(row["solution"]["item_count"], 4)
                        self.assertEqual(row["solution"]["base_version_no"], 1)
                        for field in ("created_by_name", "submitted_by_name", "reviewed_by_name"):
                            self.assertEqual(row["solution"][field], self.owner.name)
                        for item in row["products"]:
                            self.assertEqual(item["category_path"], [self.category.name, parent.name, leaf.name])
                            self.assertEqual(item["product"]["attributes"][0]["attr_value"], "白色")
                            self.assertEqual(item["quote_amount"], 450 if item["classroom_type"] == "一号" else 300)
                self.assertEqual(counts[0], counts[1], "查询数不应随项目、产品或方案人员数增长")
                self.assertLessEqual(counts[1], 12)

    def test_internal_route_requires_service_credentials(self):
        response = self.client.post(
            "/api/internal/maijie-mall/v1/crm-solution-products",
            data=json.dumps({"opportunityIds": ["crm-solution-1"]}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(json.loads(response.content)["code"], "MISSING_INTERNAL_CREDENTIALS")
