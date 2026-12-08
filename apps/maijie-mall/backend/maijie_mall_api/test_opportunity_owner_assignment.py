import json
from unittest.mock import patch

from django.test import RequestFactory, TestCase

from .api_utils import current_user
from .models import Opportunity
from .views_sales import opportunities


class OpportunityOwnerAssignmentTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()

    def request(self, method, path, payload=None, *, user_id, admin=False):
        request_method = getattr(self.factory, method.lower())
        if method.lower() == "get":
            request = request_method(path, data=payload or {})
        else:
            request = request_method(
                path,
                data=json.dumps(payload or {}),
                content_type="application/json",
            )
        request.auth_user_id = user_id
        request.auth_user_name = f"用户{user_id}"
        request.auth_actor_user_id = ""
        request.auth_actor_name = ""
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = admin
        return request

    @staticmethod
    def response_json(response):
        return json.loads(response.content.decode("utf-8"))

    @staticmethod
    def employee(user_id):
        return {
            "userId": user_id,
            "name": f"员工{user_id}",
            "avatarUrl": "",
            "status": "在职",
            "accountStatus": "启用",
        }

    @patch("maijie_mall_api.views_sales.sync_opportunity_to_crm", return_value={"ok": True})
    @patch("maijie_mall_api.views_sales.organization_user")
    def test_creator_can_assign_another_owner_and_keep_visibility_in_all_scope(self, organization_user, sync_to_crm):
        organization_user.side_effect = lambda user_id: (self.employee(user_id), 3)
        payload = {
            "name": "指定负责人项目",
            "customer_name": "测试学校",
            "stage": "following",
            "order_type": "项目销售",
            "owner_user_id": "owner-1",
        }

        response = opportunities(self.request(
            "post", "/opportunities", payload, user_id="creator-1",
        ))

        self.assertEqual(response.status_code, 201, self.response_json(response))
        item = Opportunity.objects.select_related("owner", "created_by").get()
        self.assertEqual(item.owner.auth_user_id, "owner-1")
        self.assertEqual(item.created_by.auth_user_id, "creator-1")
        self.assertIn("creator-1", item.participants)
        self.assertTrue(item.linked_crm_opportunity_id.startswith("mall-"))
        sync_to_crm.assert_called_once()

        with patch("maijie_mall_api.views_sales.sync_crm_opportunities", return_value=[]):
            creator_mine_response = opportunities(self.request(
                "get", "/opportunities", {"scope": "mine"}, user_id="creator-1",
            ))
            creator_all_response = opportunities(self.request(
                "get", "/opportunities", {"scope": "all"}, user_id="creator-1",
            ))
            owner_response = opportunities(self.request(
                "get", "/opportunities", {"scope": "mine"}, user_id="owner-1",
            ))
            hidden_response = opportunities(self.request(
                "get", "/opportunities", {"scope": "mine"}, user_id="unrelated-1",
            ))

        self.assertEqual(self.response_json(creator_mine_response)["data"]["items"], [])
        self.assertEqual(
            [row["id"] for row in self.response_json(creator_all_response)["data"]["items"]],
            [item.id],
        )
        self.assertEqual(
            [row["id"] for row in self.response_json(owner_response)["data"]["items"]],
            [item.id],
        )
        self.assertEqual(self.response_json(hidden_response)["data"]["items"], [])

    @patch("maijie_mall_api.views_sales.sync_opportunity_to_crm", return_value={"ok": True})
    @patch("maijie_mall_api.views_sales.organization_user")
    def test_creator_can_change_owner_without_losing_access(self, organization_user, sync_to_crm):
        creator = current_user(self.request("get", "/auth/me", user_id="creator-2"))
        first_owner = current_user(self.request("get", "/auth/me", user_id="owner-2"))
        opportunity = Opportunity.objects.create(
            name="可移交项目",
            customer_name="测试客户",
            owner=first_owner,
            created_by=creator,
            participants=[creator.auth_user_id],
            participant_names=[creator.name],
            order_type="产品销售",
            linked_crm_opportunity_id="mall-fixed-project",
        )
        organization_user.return_value = (self.employee("owner-3"), 4)

        with patch("maijie_mall_api.views_sales.sync_crm_opportunities", return_value=[]):
            response = opportunities(
                self.request(
                    "put",
                    f"/opportunities/{opportunity.id}",
                    {"owner_user_id": "owner-3"},
                    user_id=creator.auth_user_id,
                ),
                opportunity_id=opportunity.id,
            )

        self.assertEqual(response.status_code, 200, self.response_json(response))
        opportunity.refresh_from_db()
        self.assertEqual(opportunity.owner.auth_user_id, "owner-3")
        self.assertIn(creator.auth_user_id, opportunity.participants)
        sync_to_crm.assert_called_once()

        with patch("maijie_mall_api.views_sales.sync_crm_opportunities", return_value=[]):
            creator_mine_items = self.response_json(opportunities(self.request(
                "get", "/opportunities", {"scope": "mine"}, user_id=creator.auth_user_id,
            )))["data"]["items"]
            creator_all_items = self.response_json(opportunities(self.request(
                "get", "/opportunities", {"scope": "all"}, user_id=creator.auth_user_id,
            )))["data"]["items"]
            new_owner_items = self.response_json(opportunities(self.request(
                "get", "/opportunities", {"scope": "mine"}, user_id="owner-3",
            )))["data"]["items"]
            old_owner_items = self.response_json(opportunities(self.request(
                "get", "/opportunities", {"scope": "mine"}, user_id=first_owner.auth_user_id,
            )))["data"]["items"]

        self.assertEqual(creator_mine_items, [])
        self.assertEqual([row["id"] for row in creator_all_items], [opportunity.id])
        self.assertEqual([row["id"] for row in new_owner_items], [opportunity.id])
        self.assertEqual(old_owner_items, [])

    @patch("maijie_mall_api.views_sales.sync_crm_opportunities", return_value=[])
    def test_system_admin_mine_scope_only_returns_owned_projects(self, _sync_opportunities):
        admin = current_user(self.request(
            "get", "/auth/me", user_id="admin-owner", admin=True,
        ))
        other = current_user(self.request(
            "get", "/auth/me", user_id="other-owner",
        ))
        owned = Opportunity.objects.create(
            name="管理员负责项目",
            customer_name="客户甲",
            owner=admin,
            created_by=admin,
        )
        Opportunity.objects.create(
            name="管理员创建后转交项目",
            customer_name="客户乙",
            owner=other,
            created_by=admin,
            participants=[admin.auth_user_id],
        )

        response = opportunities(self.request(
            "get", "/opportunities", {"scope": "mine"}, user_id=admin.auth_user_id, admin=True,
        ))

        self.assertEqual(
            [row["id"] for row in self.response_json(response)["data"]["items"]],
            [owned.id],
        )

    @patch("maijie_mall_api.views_sales.organization_user", return_value=(None, 5))
    def test_inactive_owner_is_rejected(self, _organization_user):
        response = opportunities(self.request(
            "post",
            "/opportunities",
            {
                "name": "无效负责人项目",
                "customer_name": "测试客户",
                "order_type": "产品销售",
                "owner_user_id": "inactive-user",
            },
            user_id="creator-3",
        ))

        self.assertEqual(response.status_code, 422, self.response_json(response))
        self.assertEqual(self.response_json(response)["code"], "INVALID_OWNER")
        self.assertFalse(Opportunity.objects.exists())
