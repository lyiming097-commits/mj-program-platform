import json
from unittest.mock import patch

from django.test import Client, RequestFactory, TestCase
from django.urls import Resolver404, resolve
from django.utils import timezone

from .api.contract_register import contract_register, contract_register_detail, contract_register_opportunities, contract_register_orders
from .crm_client import CrmProjectClientError
from .models import AppBusinessRoleAssignment, AppPermissionRule, ContractRegister, SalesOrderRecord


class ContractRegisterTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.payload = {
            "contractNo": "HT-2026-001", "name": "教学设备购销合同", "contractType": "sales",
            "status": "draft", "partyA": "测试学校", "partyB": "测试供应商", "amount": "125600.25",
            "startDate": "2026-10-01", "endDate": "2027-10-01", "paymentTerms": "验收后支付尾款",
        }

    def call(self, method="GET", data=None, record_id=None, user="sales-1", roles=("sales",), admin=False, actor=None, orders=False, opportunities=False):
        req = getattr(self.factory, method.lower())(
            "/api/production-order-new/contract-register",
            data=data or {} if method == "GET" else json.dumps(data or {}),
            content_type="application/json",
        )
        req.auth_user_id = user
        req.auth_user_name = f"用户 {user}"
        req.auth_actor_user_id = actor or user
        req.auth_actor_name = f"操作人 {actor or user}"
        req.auth_is_proxy = bool(actor and actor != user)
        req.auth_can_use_system_admin = admin
        req.auth_token_claims = {"businessRoles": list(roles)}
        response = contract_register_opportunities(req) if opportunities else contract_register_orders(req) if orders else contract_register_detail(req, record_id) if record_id else contract_register(req)
        return response.status_code, json.loads(response.content)

    def create(self, **kwargs):
        status, result = self.call("POST", self.payload, **kwargs)
        self.assertEqual(status, 200, result)
        return result["item"]

    def test_create_read_update_filter_and_soft_delete(self):
        item = self.create()
        self.assertEqual(item["amount"], "125600.25")
        self.assertEqual(item["ownerUserId"], "sales-1")
        self.assertEqual(self.call(data={"q": "测试学校"})[1]["total"], 1)
        self.assertEqual(self.call(data={"type": "purchase"})[1]["total"], 0)
        status, updated = self.call("PUT", {**self.payload, "status": "signed", "signingDate": "2026-10-01", "updatedAt": item["updatedAt"]}, record_id=item["id"])
        self.assertEqual(status, 200, updated)
        self.assertEqual(self.call(record_id=item["id"])[1]["item"]["status"], "signed")
        status, _ = self.call("DELETE", {"updatedAt": updated["item"]["updatedAt"]}, record_id=item["id"])
        self.assertEqual(status, 200)
        self.assertEqual(self.call()[1]["total"], 0)
        self.assertIsNotNone(ContractRegister.objects.get(pk=item["id"]).deleted_at)
        self.assertEqual(self.call(record_id=item["id"])[0], 404)
        self.assertEqual(self.call("POST", self.payload)[0], 400)

    def test_removed_project_binding_is_rejected_and_routes_are_gone(self):
        status, response = self.call("POST", {**self.payload, "projectId": "old-project"})
        self.assertEqual(status, 400)
        self.assertEqual(response["code"], "PROJECT_REMOVED")
        self.assertFalse(ContractRegister.objects.exists())
        for path in ("projects", "projects/people", "projects/by-opportunity/OPP-1"):
            with self.subTest(path=path):
                with self.assertRaises(Resolver404):
                    resolve(f"/api/production-order-new/{path}")

    def test_validation_and_concurrency_preserve_saved_values(self):
        for field, value in [("contractNo", " "), ("name", ""), ("amount", "-1"), ("amount", "NaN"), ("amount", "1.234"), ("amount", "100000000000000"), ("contractType", "invalid"), ("endDate", "2026-09-01"), ("signingDate", "2026-02-31")]:
            with self.subTest(field=field, value=value):
                status, result = self.call("POST", {**self.payload, field: value})
                self.assertEqual(status, 400)
                self.assertIn(field, result["fieldErrors"])
        self.assertEqual(self.call("POST", {**self.payload, "status": "executing"})[0], 400)
        item = self.create()
        for method in ("PUT", "DELETE"):
            self.assertEqual(self.call(method, {**self.payload, "updatedAt": "stale"}, record_id=item["id"])[0], 409)
        self.assertEqual(ContractRegister.objects.get(pk=item["id"]).name, self.payload["name"])

    def test_business_role_and_object_boundaries(self):
        item = self.create()
        self.assertEqual(self.call(user="someone-else")[1]["total"], 0)
        self.assertEqual(self.call(user="someone-else", record_id=item["id"])[0], 404)
        for roles in ((), ("production",)):
            self.assertEqual(self.call(roles=roles)[0], 403)
            self.assertEqual(self.call("POST", self.payload, roles=roles)[0], 403)
            self.assertEqual(self.call(roles=roles, orders=True)[0], 403)
        self.assertEqual(self.call(user="")[0], 401)
        self.assertEqual(self.call(user="finance", roles=("finance",))[1]["total"], 1)
        self.assertEqual(self.call("POST", self.payload, roles=("finance",))[0], 403)
        self.assertEqual(self.call("PUT", {**self.payload, "updatedAt": item["updatedAt"]}, record_id=item["id"], roles=("finance",))[0], 403)
        self.assertTrue(self.call(record_id=item["id"], user="manager", roles=("manager",))[1]["item"]["canEdit"])

    def test_proxy_uses_effective_user_for_roles_scope_and_ownership(self):
        AppBusinessRoleAssignment.objects.create(employee_id="operator", employee_name="操作者", role="manager")
        self.assertEqual(self.call(user="target", actor="operator", roles=())[0], 403)
        AppBusinessRoleAssignment.objects.create(employee_id="target", employee_name="目标", role="sales")
        item = self.create(user="target", actor="operator", roles=())
        self.assertEqual(item["ownerUserId"], "target")
        self.assertEqual(ContractRegister.objects.get(pk=item["id"]).created_by_id, "operator")
        self.assertEqual(self.call(user="another-target", actor="operator")[1]["total"], 0)
        self.assertTrue(self.call(user="whitelisted-target", actor="operator", roles=(), admin=True)[1]["canCreate"])

    def test_admin_department_and_exclusion_rules_remain_authoritative(self):
        self.create()
        AppPermissionRule.objects.create(permission="admin", scope_type="departmentSub", target_id="10")
        with patch("production_order_new_api.permissions.get_auth_user_department_scope", return_value={"directDepartmentIds": {"11"}, "ancestorDepartmentIds": {"10", "11"}}):
            self.assertEqual(self.call(user="department-admin", roles=())[1]["total"], 1)
            AppPermissionRule.objects.create(permission="admin", scope_type="employee", target_id="department-admin")
            AppPermissionRule.objects.create(permission="admin", scope_type="excludedEmployee", target_id="department-admin")
            self.assertEqual(self.call(user="department-admin", roles=())[0], 403)

    def test_order_link_is_scoped_and_draft_contract_does_not_increase_amount(self):
        own = SalesOrderRecord.objects.create(order_no="SO-1", project_name="项目甲", owner_user_id="sales-1", business_user_id="handler-1", locked_at=timezone.now())
        foreign = SalesOrderRecord.objects.create(order_no="SO-2", owner_user_id="other")
        self.assertEqual(self.call("POST", {**self.payload, "orderId": str(foreign.pk)})[0], 404)
        self.payload["orderId"] = str(own.pk)
        item = self.create()
        self.assertEqual(item["orderLabel"], own.business_no + " · 项目甲")
        self.assertEqual(self.call(user="handler-1", roles=("handler",))[1]["total"], 1)
        self.assertFalse(self.call(user="handler-1", roles=("handler",))[1]["items"][0]["canEdit"])
        own.refresh_from_db()
        self.assertEqual(own.contract_amount, 0)
        options = self.call(orders=True)[1]["items"]
        self.assertEqual([option["value"] for option in options], [str(own.pk)])

    def test_pagination_and_filtered_total_amount(self):
        for index in range(23):
            ContractRegister.objects.create(contract_no=f"HT-{index}", name="批量合同", party_a="甲", party_b="乙", amount="10.10", owner_user_id="sales-1", owner_name="销售", status="signed" if index < 3 else "draft")
        result = self.call(data={"page": 2})[1]
        self.assertEqual(len(result["items"]), 3)
        self.assertEqual(result["total"], 23)
        self.assertEqual(self.call(data={"page": 999})[1]["page"], 2)
        self.assertEqual(self.call(data={"status": "signed"})[1]["total"], 3)
        self.assertEqual(float(self.call(data={"status": "signed"})[1]["totalAmount"]), 30.3)

    def test_http_requires_authentication(self):
        response = Client().get("/api/production-order-new/contract-register")
        self.assertEqual(response.status_code, 401)

    @patch("production_order_new_api.api.contract_register.extract_request_auth_token", return_value="effective-user-token")
    @patch("production_order_new_api.api.contract_register.list_crm_opportunities")
    def test_opportunity_search_uses_crm_scope_and_effective_session(self, lookup, token):
        lookup.return_value = {"items": [{"id": "OPP-1", "name": "设备项目", "customerName": "项目客户"}]}
        status, payload = self.call(opportunities=True, data={"q": "项目客户"}, user="target", actor="operator")
        self.assertEqual(status, 200)
        self.assertEqual(payload["items"], [{"value": "OPP-1", "label": "设备项目", "description": "项目客户", "searchText": "项目客户"}])
        lookup.assert_called_once_with({"view": "list-lite", "q": "项目客户", "page": 1, "pageSize": 100}, "effective-user-token", request_id="")
        lookup.reset_mock()
        self.assertEqual(self.call(opportunities=True, roles=())[0], 403)
        lookup.assert_not_called()
        lookup.side_effect = CrmProjectClientError("CRM 暂不可用", 503, "CRM_UNAVAILABLE")
        self.assertEqual(self.call(opportunities=True)[0], 503)

    @patch("production_order_new_api.api.contract_register.extract_request_auth_token", return_value="effective-user-token")
    @patch("production_order_new_api.api.contract_register.get_crm_opportunity")
    def test_opportunity_link_roundtrip_trusts_crm_and_preserves_legacy_order(self, lookup, token):
        lookup.return_value = {"item": {"id": "OPP-1", "name": "CRM 权威商机", "customerName": "CRM 客户"}}
        own = SalesOrderRecord.objects.create(order_no="SO-CRM-LINK", owner_user_id="sales-1", locked_at=timezone.now())
        self.payload.update({"orderId": str(own.pk), "opportunityId": "OPP-1", "opportunityName": "伪造名称"})
        item = self.create()
        lookup.assert_called_once_with("OPP-1", "effective-user-token", request_id="")
        self.assertEqual(item["opportunityName"], "CRM 权威商机")
        self.assertEqual(item["opportunityCustomerName"], "CRM 客户")
        self.assertEqual(self.call(record_id=item["id"])[1]["item"]["opportunityId"], "OPP-1")
        self.assertEqual(self.call(data={"q": "权威商机"})[1]["total"], 1)
        lookup.reset_mock()
        lookup.side_effect = CrmProjectClientError("CRM 暂不可用", 503, "CRM_UNAVAILABLE")
        # Editing an already verified reference remains possible offline. New
        # clients omit the old order field; that must not clear historical links.
        payload = {key: value for key, value in self.payload.items() if key != "orderId"}
        status, updated = self.call("PUT", {**payload, "notes": "修改备注", "updatedAt": item["updatedAt"]}, record_id=item["id"])
        self.assertEqual(status, 200, updated)
        self.assertEqual(updated["item"]["orderId"], str(own.pk))
        lookup.assert_not_called()
        status, cleared = self.call("PUT", {**payload, "opportunityId": "", "updatedAt": updated["item"]["updatedAt"]}, record_id=item["id"])
        self.assertEqual(status, 200, cleared)
        self.assertEqual(cleared["item"]["opportunityId"], "")
        self.assertEqual(cleared["item"]["opportunityName"], "")
        self.assertEqual(cleared["item"]["orderId"], str(own.pk))
        own.refresh_from_db()
        self.assertEqual(own.contract_amount, 0)

    @patch("production_order_new_api.api.contract_register.get_crm_opportunity")
    def test_invalid_or_forbidden_opportunity_does_not_change_saved_contract(self, lookup):
        item = self.create()
        for failure in (403, 404, 503):
            with self.subTest(status=failure):
                lookup.side_effect = CrmProjectClientError("商机不可用", failure, "CRM_REFERENCE_ERROR")
                status, payload = self.call("PUT", {**self.payload, "name": "不应保存", "opportunityId": "OPP-DENIED", "updatedAt": item["updatedAt"]}, record_id=item["id"])
                self.assertEqual(status, 503 if failure == 503 else 400)
                if failure != 503:
                    self.assertIn("opportunityId", payload["fieldErrors"])
                saved = ContractRegister.objects.get(pk=item["id"])
                self.assertEqual(saved.name, self.payload["name"])
                self.assertEqual(saved.crm_opportunity_id, "")
        lookup.side_effect = None
        lookup.return_value = {"item": {"id": "another-opportunity", "name": "不应保存"}}
        self.assertEqual(self.call("POST", {**self.payload, "contractNo": "HT-MISMATCH", "opportunityId": "OPP-1"})[0], 400)
        self.assertEqual(ContractRegister.objects.count(), 1)
