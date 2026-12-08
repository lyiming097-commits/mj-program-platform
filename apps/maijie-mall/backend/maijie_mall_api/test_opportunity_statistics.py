import json
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.core.cache import cache
from django.test import RequestFactory, TestCase
from django.utils import timezone

from .models import AppUser, Category, Opportunity, Product, Role, Solution, SolutionItem, TempProduct
from .views_statistics import opportunity_statistics


class OpportunityStatisticsTests(TestCase):
    def setUp(self):
        cache.clear()
        self.factory = RequestFactory()
        self.owner = AppUser.objects.create(auth_user_id="statistics-owner", name="统计负责人")
        self.owner.roles.add(Role.objects.get(code="admin"))
        self.other = AppUser.objects.create(auth_user_id="statistics-other", name="其他负责人")
        category = Category.objects.create(name="统计分类")
        self.product = Product.objects.create(
            name="统计讲台",
            model="ST-01",
            brand="迈杰",
            unit="台",
            category=category,
            status="active",
        )
        self.opportunity = Opportunity.objects.create(
            source_opportunity_id="crm-statistics-visible",
            name="统计项目",
            customer_name="统计客户",
            owner=self.owner,
            order_type="产品销售",
            stage="following",
        )
        self.current_solution = Solution.objects.create(
            opportunity=self.opportunity,
            name="当前方案",
            review_status="approved",
            version_no=2,
            is_current=True,
        )
        SolutionItem.objects.create(
            solution=self.current_solution,
            product=self.product,
            snapshot_json={
                "name": self.product.name,
                "model": self.product.model,
                "brand": self.product.brand,
                "unit": self.product.unit,
                "category_name": category.name,
            },
            quantity=Decimal("2.5"),
            a1_unit_price=Decimal("60.00"),
            actual_factory_unit_price=Decimal("100.00"),
        )
        old_solution = Solution.objects.create(
            opportunity=self.opportunity,
            name="历史方案",
            review_status="approved",
            version_no=1,
            is_current=False,
            updated_at=timezone.now() - timedelta(days=60),
        )
        SolutionItem.objects.create(
            solution=old_solution,
            product=self.product,
            snapshot_json={"name": self.product.name},
            quantity=Decimal("99"),
            a1_unit_price=Decimal("1.00"),
            actual_factory_unit_price=Decimal("1000.00"),
        )
        hidden_opportunity = Opportunity.objects.create(
            source_opportunity_id="crm-statistics-hidden",
            name="不可见项目",
            customer_name="其他客户",
            owner=self.other,
            order_type="产品销售",
        )
        hidden_solution = Solution.objects.create(
            opportunity=hidden_opportunity,
            name="不可见方案",
            review_status="approved",
            version_no=1,
            is_current=True,
        )
        SolutionItem.objects.create(
            solution=hidden_solution,
            product=self.product,
            snapshot_json={"name": self.product.name},
            quantity=Decimal("8"),
            a1_unit_price=Decimal("10.00"),
            actual_factory_unit_price=Decimal("200.00"),
        )

    def request(self, params=None):
        request = self.factory.get("/api/maijie-mall/opportunities/statistics", data=params or {})
        request.auth_user_id = self.owner.auth_user_id
        request.auth_user_name = self.owner.name
        request.auth_actor_user_id = ""
        request.auth_actor_name = ""
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = False
        return request

    def load(self, params=None, *, visible_ids=None):
        with patch(
            "maijie_mall_api.views_statistics.sync_crm_opportunities",
            return_value=(visible_ids or [self.opportunity.id], False),
        ):
            response = opportunity_statistics(self.request(params))
        self.assertEqual(response.status_code, 200, response.content)
        return json.loads(response.content)["data"]

    def test_statistics_use_only_current_visible_solution(self):
        data = self.load()

        self.assertEqual(data["summary"]["project_count"], 1)
        self.assertEqual(data["summary"]["product_count"], 1)
        self.assertEqual(data["summary"]["quantity"], 2.5)
        self.assertEqual(data["summary"]["sales_amount"], 250.0)
        self.assertEqual(data["summary"]["cost_amount"], 150.0)
        self.assertEqual(data["summary"]["profit_amount"], 100.0)
        self.assertEqual(data["summary"]["gross_margin_rate"], 40.0)
        self.assertEqual(data["products"][0]["name"], "统计讲台")
        self.assertEqual(data["products"][0]["project_count"], 1)
        self.assertEqual(data["owners"][0]["name"], "统计负责人")
        self.assertEqual(data["customers"][0]["name"], "统计客户")

    def test_imported_project_total_is_not_treated_as_a_product(self):
        SolutionItem.objects.create(
            solution=self.current_solution,
            snapshot_json={
                "name": "项目",
                "unit": "个",
                "operation_statistics_import": {
                    "document_number": "PROJECT-TOTAL-001",
                },
            },
            quantity=Decimal("1"),
            actual_factory_unit_price=Decimal("500.00"),
        )

        data = self.load()

        self.assertEqual(data["summary"]["sales_amount"], 750.0)
        self.assertEqual(data["summary"]["product_count"], 1)
        self.assertEqual(data["summary"]["quantity"], 2.5)
        self.assertEqual([row["name"] for row in data["products"]], ["统计讲台"])
        self.assertEqual(data["owners"][0]["sales_amount"], 750.0)
        self.assertEqual(data["owners"][0]["quantity"], 2.5)

    def test_statistics_group_products_by_commodity_short_name(self):
        commodity = {
            "id": 901,
            "name": "多功能电子讲台",
            "shortName": "商品简称",
        }
        self.product.commodity_info = commodity
        self.product.save(update_fields=["commodity_info", "updated_at"])
        another_product = Product.objects.create(
            name="统计讲台另一款",
            model="ST-02",
            brand="迈杰",
            unit="台",
            category=self.product.category,
            commodity_info={**commodity, "isRepresentative": True},
            status="active",
        )
        SolutionItem.objects.create(
            solution=self.current_solution,
            product=another_product,
            snapshot_json={"name": another_product.name, "short_name": another_product.name},
            quantity=Decimal("1"),
            a1_unit_price=Decimal("30.00"),
            actual_factory_unit_price=Decimal("50.00"),
        )

        data = self.load()

        self.assertEqual(data["summary"]["product_count"], 1)
        self.assertEqual(data["products"][0]["name"], "商品简称")
        self.assertEqual(data["products"][0]["quantity"], 3.5)
        self.assertEqual(data["products"][0]["sales_amount"], 300.0)
        self.assertEqual(data["products"][0]["detail_product_id"], another_product.id)
        self.assertEqual(data["products"][0]["detail_product_type"], "product")

    def test_statistics_links_temp_products_to_their_detail(self):
        temp_product = TempProduct.objects.create(
            name="临时教学资源处理主机",
            model="TEMP-HOST-01",
            brand="迈杰",
            created_by=self.owner,
        )
        SolutionItem.objects.create(
            solution=self.current_solution,
            snapshot_json={
                "name": temp_product.name,
                "model": temp_product.model,
                "brand": temp_product.brand,
                "temp_product_id": temp_product.id,
            },
            quantity=Decimal("1"),
            a1_unit_price=Decimal("100.00"),
            actual_factory_unit_price=Decimal("200.00"),
        )

        data = self.load()
        row = next(item for item in data["products"] if item["key"] == f"temp:{temp_product.id}")

        self.assertEqual(row["name"], temp_product.name)
        self.assertEqual(row["detail_product_id"], temp_product.id)
        self.assertEqual(row["detail_product_type"], "temp")

    def test_statistics_does_not_link_missing_temp_products(self):
        SolutionItem.objects.create(
            solution=self.current_solution,
            snapshot_json={
                "name": "已删除的临时商品",
                "model": "DELETED-TEMP-01",
                "temp_product_id": 999999,
            },
            quantity=Decimal("1"),
            actual_factory_unit_price=Decimal("200.00"),
        )

        data = self.load()
        row = next(item for item in data["products"] if item["name"] == "已删除的临时商品")

        self.assertIsNone(row["detail_product_id"])
        self.assertEqual(row["detail_product_type"], "")

    def test_statistics_requires_mall_admin(self):
        self.owner.roles.clear()

        response = opportunity_statistics(self.request())

        self.assertEqual(response.status_code, 403)
        self.assertEqual(json.loads(response.content)["code"], "FORBIDDEN")

    def test_statistics_cache_can_be_bypassed_by_manual_refresh(self):
        with patch(
            "maijie_mall_api.views_statistics.sync_crm_opportunities",
            return_value=([self.opportunity.id], False),
        ) as sync:
            first = opportunity_statistics(self.request())
            second = opportunity_statistics(self.request())
            refreshed = opportunity_statistics(self.request({"refresh": "1"}))

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(refreshed.status_code, 200)
        self.assertEqual(sync.call_count, 2)

    def test_filters_and_date_validation(self):
        excluded = self.load({"order_type": "项目销售"})
        self.assertEqual(excluded["summary"]["project_count"], 0)

        today = timezone.localdate()
        included = self.load({
            "start_date": (today - timedelta(days=1)).isoformat(),
            "end_date": today.isoformat(),
            "owner_id": str(self.owner.id),
        })
        self.assertEqual(included["summary"]["sales_amount"], 250.0)

        with patch(
            "maijie_mall_api.views_statistics.sync_crm_opportunities",
            return_value=([self.opportunity.id], False),
        ):
            invalid = opportunity_statistics(self.request({
                "start_date": today.isoformat(),
                "end_date": (today - timedelta(days=1)).isoformat(),
            }))
        self.assertEqual(invalid.status_code, 422)
        self.assertEqual(json.loads(invalid.content)["code"], "INVALID_DATE_RANGE")

    def test_imported_statistics_use_original_order_date(self):
        source_date = timezone.localdate() - timedelta(days=60)
        excel_serial = (source_date - date(1899, 12, 30)).days
        imported_opportunity = Opportunity.objects.create(
            source_opportunity_id="crm-statistics-imported",
            name="历史经营项目",
            customer_name="历史客户",
            owner=self.owner,
            order_type="产品销售",
        )
        imported_solution = Solution.objects.create(
            opportunity=imported_opportunity,
            name="历史经营方案",
            review_status="approved",
            version_no=1,
            is_current=True,
            opportunity_snapshot={
                "operation_statistics_import": {
                    "batch": "statistics-test",
                },
            },
        )
        SolutionItem.objects.create(
            solution=imported_solution,
            product=self.product,
            snapshot_json={
                "name": self.product.name,
                "operation_statistics_import": {
                    "raw_cells": {"B": str(excel_serial)},
                },
            },
            quantity=Decimal("4"),
            a1_unit_price=Decimal("50.00"),
            actual_factory_unit_price=Decimal("100.00"),
        )
        visible_ids = [self.opportunity.id, imported_opportunity.id]

        historical = self.load({
            "start_date": source_date.isoformat(),
            "end_date": source_date.isoformat(),
        }, visible_ids=visible_ids)
        today = timezone.localdate()
        current = self.load({
            "start_date": today.isoformat(),
            "end_date": today.isoformat(),
        }, visible_ids=visible_ids)

        self.assertEqual(historical["summary"]["project_count"], 1)
        self.assertEqual(historical["summary"]["quantity"], 4.0)
        self.assertEqual(historical["trend"][0]["key"], source_date.isoformat())
        self.assertEqual(current["summary"]["project_count"], 1)
        self.assertEqual(current["summary"]["quantity"], 2.5)

    def test_project_sales_multiply_quantity_by_classroom_count(self):
        opportunity = Opportunity.objects.create(
            source_opportunity_id="crm-statistics-classrooms",
            name="教室统计项目",
            customer_name="教室客户",
            owner=self.owner,
            order_type="项目销售",
            stage="solution_design",
        )
        solution = Solution.objects.create(
            opportunity=opportunity,
            name="教室方案",
            review_status="approved",
            version_no=1,
            is_current=True,
            classroom_configs={"智慧教室": {"count": 3}},
        )
        SolutionItem.objects.create(
            solution=solution,
            product=self.product,
            snapshot_json={"name": self.product.name, "unit": "台"},
            classroom_type="智慧教室",
            quantity=Decimal("1.5"),
            a1_unit_price=Decimal("100.00"),
            actual_factory_unit_price=Decimal("200.00"),
        )

        data = self.load(
            {"order_type": "项目销售"},
            visible_ids=[self.opportunity.id, opportunity.id],
        )

        self.assertEqual(data["summary"]["project_count"], 1)
        self.assertEqual(data["summary"]["quantity"], 4.5)
        self.assertEqual(data["summary"]["sales_amount"], 900.0)
        self.assertEqual(data["summary"]["cost_amount"], 450.0)
        self.assertEqual(data["summary"]["profit_amount"], 450.0)
