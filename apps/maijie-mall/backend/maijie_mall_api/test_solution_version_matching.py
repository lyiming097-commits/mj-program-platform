import json

from django.test import RequestFactory, TestCase

from .models import AppUser, Opportunity, Solution
from .views_sales import solutions


class SolutionVersionMatchingTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.user = AppUser.objects.create(
            auth_user_id="version-match-owner",
            name="方案作者",
            can_use_system_admin=True,
        )
        self.opportunity = Opportunity.objects.create(
            name="版本匹配校验商机",
            customer_name="测试客户",
            owner=self.user,
            created_by=self.user,
        )
        self.solution = Solution.objects.create(
            opportunity=self.opportunity,
            name="版本匹配校验方案",
            created_by=self.user,
            review_status="approved",
            is_current=True,
        )

    def request(self, payload):
        request = self.factory.post(
            f"/solutions/{self.solution.id}/versions",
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

    def save_version(self, items):
        return solutions(
            self.request({
                "name": self.solution.name,
                "change_description": "验证匹配完成规则",
                "classroom_configs": {},
                "items": items,
            }),
            solution_id=self.solution.id,
            action="versions",
        )

    def test_rejects_version_when_product_or_parameter_matches_are_unresolved(self):
        response = self.save_version([
            {"snapshot_json": {"name": "商品待匹配", "import_unmatched": True}},
            {"snapshot_json": {"name": "参数待匹配", "import_parameter_unmatched": True}},
        ])

        payload = json.loads(response.content)
        self.assertEqual(response.status_code, 422)
        self.assertEqual(payload["code"], "SOLUTION_MATCH_INCOMPLETE")
        self.assertIn("1 项等待商品匹配", payload["message"])
        self.assertIn("1 项等待参数匹配", payload["message"])
        self.assertFalse(Solution.objects.filter(
            repository_id=self.solution.repository_id,
            version_no__gt=0,
        ).exists())
        self.solution.refresh_from_db()
        self.assertTrue(self.solution.is_current)

    def test_allows_version_when_match_flags_are_resolved(self):
        response = self.save_version([
            {
                "snapshot_json": {
                    "name": "已匹配商品",
                    "import_unmatched": False,
                    "import_parameter_unmatched": False,
                },
                "quantity": 1,
            },
        ])

        self.assertEqual(response.status_code, 201, json.loads(response.content))
        self.assertTrue(Solution.objects.filter(
            repository_id=self.solution.repository_id,
            version_no=1,
        ).exists())
