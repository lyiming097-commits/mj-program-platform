import json
from unittest.mock import patch

from django.test import RequestFactory, TestCase
from django.urls import resolve

from .api.order_applications import order_application_directory
from .models import AppBusinessRoleAssignment, AppPermissionRule
from .org_client import AuthOrgClientError


class OrderRoleCandidateTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.enterContext(patch("production_order_new_api.services.order_stage_access.get_request_app_permission", return_value=""))
        self.enterContext(patch(
            "production_order_new_api.services.business_role_permissions.get_auth_user_department_scope",
            return_value={"directDepartmentIds": set(), "ancestorDepartmentIds": set(), "orgRevision": 24},
        ))
        departments = [{"deptId": 1}, {"deptId": 2, "parentDeptId": 1}, {"deptId": 3}]
        def person(user, dept, **extra):
            return {"userId": user, "name": user, "status": "active", "accountStatus": "enabled",
                    "departments": [{"deptId": dept, "name": f"部门{dept}"}], **extra}
        employees = [
            person("sales-direct", 3, name="张三", pinyin="zhangsan", pinyinInitials="zs"),
            person("sales-root", 1), person("handler-child", 2), person("both", 2),
            person("excluded", 2), person("legacy", 3), person("outside", 3),
            person("left", 2, status="inactive"), person("disabled", 2, accountStatus="disabled"),
        ]
        self.snapshot = self.enterContext(patch(
            "production_order_new_api.services.order_role_candidates.get_auth_organization_snapshot",
            return_value=(departments, employees, 24),
        ))
        AppBusinessRoleAssignment.objects.create(employee_id="viewer", role="sales")

    def request(self, user="viewer", actor=None, method="get"):
        request = getattr(self.factory, method)("/api/production-order-new/order-applications/directory")
        request.auth_user_id = user
        request.auth_user_name = user
        request.auth_actor_user_id = actor or user
        request.auth_is_proxy = bool(actor)
        response = order_application_directory(request)
        return response, json.loads(response.content) if response.content else {}

    def rule(self, role, scope, target):
        AppPermissionRule.objects.create(permission=role, scope_type=scope, target_id=target)

    def test_candidates_match_direct_department_subtree_exclusions_and_active_directory(self):
        self.rule("sales", "employee", "sales-direct")
        self.rule("sales", "department", "1")
        self.rule("handler", "departmentSub", "1")
        self.rule("sales", "employee", "both")
        self.rule("handler", "employee", "excluded")
        self.rule("handler", "excludedEmployee", "excluded")
        for user in ("legacy", "left", "disabled", "missing"):
            AppBusinessRoleAssignment.objects.create(employee_id=user, role="handler")
        response, result = self.request()
        self.assertEqual(response.status_code, 200, result)
        self.assertEqual({row["id"] for row in result["sales"]}, {"sales-direct", "sales-root", "both"})
        self.assertEqual({row["id"] for row in result["handlers"]}, {"sales-root", "handler-child", "both", "legacy"})
        zhang = next(row for row in result["sales"] if row["id"] == "sales-direct")
        self.assertEqual(zhang, {"id": "sales-direct", "userId": "sales-direct", "name": "张三",
                                 "departments": ["部门3"], "pinyin": "zhangsan", "pinyinInitials": "zs"})
        self.assertEqual(result["orgRevision"], 24)
        self.assertTrue(result["capabilities"]["orderRoleCandidates"])
        self.snapshot.assert_called_once_with()

    def test_endpoint_uses_effective_roles_and_does_not_inherit_proxy_operator(self):
        AppBusinessRoleAssignment.objects.create(employee_id="handler", role="handler")
        AppBusinessRoleAssignment.objects.create(employee_id="operator", role="manager")
        AppBusinessRoleAssignment.objects.create(employee_id="finance", role="finance")
        for user in ("", "no-role", "finance"):
            response, result = self.request(user, actor="operator")
            self.assertEqual(response.status_code, 403, result)
            self.assertEqual(result["code"], "ORDER_APPLICATION_FORBIDDEN")
        self.snapshot.assert_not_called()
        self.assertEqual(self.request("handler", actor="operator")[0].status_code, 200)
        self.rule("handler", "excludedEmployee", "handler")
        self.assertEqual(self.request("handler", actor="operator")[0].status_code, 403)
        with patch("production_order_new_api.services.order_stage_access.get_request_app_permission", return_value="admin"):
            self.assertEqual(self.request("admin-target", actor="viewer")[0].status_code, 200)

    def test_directory_failure_is_retryable_and_never_returns_partial_candidates(self):
        self.snapshot.side_effect = AuthOrgClientError("unavailable")
        response, result = self.request()
        self.assertEqual(response.status_code, 503, result)
        self.assertEqual(result["code"], "AUTH_ORG_UNAVAILABLE")
        self.assertNotIn("sales", result)
        self.assertNotIn("handlers", result)

    def test_directory_route_is_read_only(self):
        self.assertIs(resolve("/api/production-order-new/order-applications/directory").func, order_application_directory)
        self.assertEqual(self.request(method="post")[0].status_code, 405)
        self.snapshot.assert_not_called()
