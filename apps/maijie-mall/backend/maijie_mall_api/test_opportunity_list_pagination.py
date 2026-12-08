import json
from decimal import Decimal
from unittest.mock import patch

from django.test import RequestFactory, TestCase

from .models import AppUser, Opportunity, Solution
from .views_sales import opportunities


class OpportunityListPaginationTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.owner = AppUser.objects.create(auth_user_id="crm-reader", name="CRM 读取人")
        self.other = AppUser.objects.create(auth_user_id="other-reader", name="其他人")
        self.owned = [
            Opportunity.objects.create(
                source_opportunity_id=f"crm-project-{index:02d}",
                name=f"项目 {index:02d}",
                customer_name="客户",
                owner=self.owner,
                solution_amount=Decimal("123.45"),
            )
            for index in range(23)
        ]
        Opportunity.objects.create(name="其他人的项目", customer_name="客户", owner=self.other)

    def list(self, params=None, *, admin=False):
        request = self.factory.get("/api/maijie-mall/opportunities", data=params or {})
        request.auth_user_id = self.owner.auth_user_id
        request.auth_user_name = self.owner.name
        request.auth_can_use_system_admin = admin
        with patch(
            "maijie_mall_api.views_sales.sync_crm_opportunities",
            return_value=[row.id for row in self.owned],
        ):
            response = opportunities(request)
        self.assertEqual(response.status_code, 200, response.content)
        return json.loads(response.content)["data"]

    def test_summary_without_pagination_returns_all_visible_projects_and_crm_amounts(self):
        data = self.list({"view": "summary"})
        self.assertFalse(data["paginated"])
        self.assertEqual(data["total"], 23)
        self.assertEqual(data["page"], 1)
        self.assertEqual(data["page_size"], 23)
        self.assertEqual({row["source_opportunity_id"] for row in data["items"]}, {
            f"crm-project-{index:02d}" for index in range(23)
        })
        self.assertTrue(all(row["solution_amount"] == 123.45 for row in data["items"]))

    def test_page_and_size_are_independently_optional_and_remain_capped(self):
        all_rows = self.list({"view": "summary"})["items"]
        first_page = self.list({"view": "summary", "page_size": "7"})
        second_page = self.list({"view": "summary", "page": "2", "page_size": "7"})
        default_size = self.list({"view": "summary", "page": "2"})
        large_page = self.list({"view": "summary", "page_size": "10000"})

        self.assertTrue(first_page["paginated"])
        self.assertEqual(first_page["page_size"], 7)
        self.assertEqual(first_page["total"], 23)
        self.assertEqual([row["id"] for row in first_page["items"]], [row["id"] for row in all_rows[:7]])
        self.assertEqual([row["id"] for row in second_page["items"]], [row["id"] for row in all_rows[7:14]])
        self.assertEqual(default_size["page_size"], 20)
        self.assertEqual([row["id"] for row in default_size["items"]], [row["id"] for row in all_rows[20:]])
        self.assertEqual(large_page["page_size"], 1000)

    def test_full_unpaged_list_retains_visibility_and_empty_response_shape(self):
        full = self.list()
        self.assertEqual(len(full["items"]), 23)
        self.assertNotIn(self.other.id, {row["owner_id"] for row in full["items"]})

        Opportunity.objects.all().delete()
        empty = self.list({"view": "summary"})
        self.assertEqual(empty["items"], [])
        self.assertEqual(empty["total"], 0)
        self.assertEqual(empty["page_size"], 0)
        self.assertFalse(empty["paginated"])

    def test_summary_uses_highest_amount_current_solution_as_default(self):
        opportunity = self.owned[0]
        smaller = Solution.objects.create(
            opportunity=opportunity,
            name="增加方案",
            review_status="approved",
            is_current=True,
            total_amount=Decimal("0.00"),
        )
        larger = Solution.objects.create(
            opportunity=opportunity,
            name="主方案",
            review_status="approved",
            is_current=True,
            total_amount=Decimal("395000.00"),
        )

        item = next(row for row in self.list({"view": "summary"})["items"] if row["id"] == opportunity.id)

        self.assertNotEqual(smaller.id, larger.id)
        self.assertEqual(item["solution_id"], larger.id)
