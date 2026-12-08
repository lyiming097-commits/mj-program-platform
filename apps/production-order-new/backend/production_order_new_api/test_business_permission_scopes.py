import json
from unittest.mock import patch

from django.test import RequestFactory, TestCase

from . import views
from .api.common import authorized_orders, configured_business_roles
from .api.contract_register import access as contract_access
from .api.order_applications import order_applications
from .models import AppBusinessRoleAssignment, AppBusinessRoleAudit, AppConfigurationRevision, AppPermissionRule, ProductionOrder
from .org_client import AuthOrgClientError
from .permissions import get_user_app_permission
from .services.business_role_permissions import business_role_member_ids, configured_user_roles
from .services.business_roles import replace_business_roles
from .services.order_stage_access import can_apply_order, can_enter_order


class BusinessPermissionScopeTests(TestCase):
    departments = [
        {"deptId": 1, "name": "总部", "parentDeptId": None},
        {"deptId": 2, "name": "商务部", "parentDeptId": 1},
        {"deptId": 3, "name": "商务一组", "parentDeptId": 2},
    ]
    employees = [
        {"userId": "sales", "name": "销售甲", "status": "active", "accountStatus": "enabled", "departments": [{"deptId": 1}]},
        {"userId": "handler", "name": "商务乙", "status": "active", "accountStatus": "enabled", "departments": [{"deptId": 2}]},
        {"userId": "child", "name": "商务丙", "status": "active", "accountStatus": "enabled", "departments": [{"deptId": 3}]},
        {"userId": "left", "name": "离职人员", "status": "inactive", "accountStatus": "disabled", "departments": [{"deptId": 2}]},
    ]

    def setUp(self):
        self.factory = RequestFactory()
        self.snapshot = (self.departments, self.employees, 12)
        self.enterContext(patch("production_order_new_api.views.get_auth_organization_snapshot", return_value=self.snapshot))
        self.enterContext(patch("production_order_new_api.services.business_role_permissions.get_auth_organization_snapshot", return_value=self.snapshot))
        self.enterContext(patch("production_order_new_api.services.order_role_candidates.get_auth_organization_snapshot", return_value=self.snapshot))
        self.scope = self.enterContext(patch("production_order_new_api.services.business_role_permissions.get_auth_user_department_scope", side_effect=self.user_scope))

    def user_scope(self, user_id):
        direct = {"sales": {"1"}, "handler": {"2"}, "child": {"3"}}.get(user_id, set())
        ancestors = {"sales": {"1"}, "handler": {"1", "2"}, "child": {"1", "2", "3"}}.get(user_id, set())
        return {"directDepartmentIds": direct, "ancestorDepartmentIds": ancestors, "orgRevision": 12}

    def request(self, method="get", payload=None, *, user="admin", actor=None, admin=True):
        request = getattr(self.factory, method)("/api/production-order-new/permissions", data=json.dumps(payload or {}), content_type="application/json") if method != "get" else self.factory.get("/")
        request.auth_user_id = user
        request.auth_user_name = user
        request.auth_actor_user_id = actor or user
        request.auth_actor_name = actor or user
        request.auth_is_proxy = bool(actor)
        request.auth_can_use_system_admin = admin
        return request

    def save(self, items, **overrides):
        revision = str(AppConfigurationRevision.objects.get_or_create(key="permissions", defaults={"revision": 1})[0].revision)
        payload = {"items": items, "revision": revision, "orgRevision": "12", "businessRolePermissions": True, **overrides}
        return views.permissions_collection(self.request("post", payload))

    @staticmethod
    def rule(role, scope, target):
        return {"permission": role, "scopeType": scope, "targetId": target, "targetName": "不可信名称"}

    def add_rule(self, role, scope, target):
        return AppPermissionRule.objects.create(permission=role, scope_type=scope, target_id=target)

    def test_unified_round_trip_preserves_other_posts_and_projects_existing_assignments(self):
        AppBusinessRoleAssignment.objects.create(employee_id="sales", employee_name="旧名称", role="sales")
        finance = AppBusinessRoleAssignment.objects.create(employee_id="handler", role="finance")
        initial = json.loads(views.permissions_collection(self.request()).content)
        self.assertTrue(initial["capabilities"]["businessRolePermissions"])
        self.assertEqual([(row["permission"], row["scopeType"], row["targetId"]) for row in initial["items"]], [("sales", "employee", "sales")])
        result = self.save([self.rule("sales", "employee", "sales"), self.rule("handler", "departmentSub", "2")])
        self.assertEqual(result.status_code, 200, result.content)
        data = json.loads(result.content)
        self.assertEqual(data["revision"], "2")
        self.assertTrue(data["capabilities"]["businessRolePermissions"])
        self.assertEqual({row["targetName"] for row in data["items"]}, {"销售甲", "商务部"})
        self.assertTrue(AppBusinessRoleAssignment.objects.filter(pk=finance.pk).exists())
        self.assertEqual(configured_business_roles(self.request(user="sales", admin=False)), {"sales"})
        session = json.loads(views.session(self.request(user="child", admin=False)).content)
        self.assertEqual(session["businessRoles"], ["handler"])
        self.assertFalse(session["canManageApp"])
        self.assertEqual(get_user_app_permission("child"), "")
        self.assertTrue(can_apply_order(self.request(user="sales", admin=False)))
        self.assertFalse(can_enter_order(self.request(user="sales", admin=False)))
        self.assertTrue(can_enter_order(self.request(user="child", admin=False)))
        self.assertTrue(can_apply_order(self.request(user="child", admin=False)))
        self.assertEqual(contract_access(self.request(user="child", admin=False))[1], {"handler"})

    def test_department_only_and_descendants_follow_current_directory(self):
        rule = self.add_rule("handler", "department", "2")
        self.assertEqual(configured_user_roles("handler"), {"handler"})
        self.assertEqual(configured_user_roles("child"), set())
        self.assertEqual(business_role_member_ids("handler"), {"handler"})
        rule.scope_type = "departmentSub"
        rule.save()
        self.assertEqual(configured_user_roles("child"), {"handler"})
        self.assertEqual(business_role_member_ids("handler"), {"handler", "child"})
        self.scope.side_effect = None
        self.scope.return_value = {"directDepartmentIds": {"8"}, "ancestorDepartmentIds": {"8"}, "orgRevision": 13}
        self.assertEqual(configured_user_roles("child"), set())

    def test_exclusion_wins_over_department_legacy_and_claims_only_for_its_post(self):
        AppBusinessRoleAssignment.objects.create(employee_id="child", role="handler")
        AppBusinessRoleAssignment.objects.create(employee_id="child", role="sales")
        self.add_rule("handler", "departmentSub", "2")
        excluded = self.add_rule("handler", "excludedEmployee", "child")
        self.assertEqual(configured_user_roles("child", {"handler"}), {"sales"})
        self.assertEqual(business_role_member_ids("handler"), {"handler"})
        self.assertFalse(can_enter_order(self.request(user="child", admin=False)))
        self.assertTrue(can_apply_order(self.request(user="child", admin=False)))
        excluded.delete()
        self.assertEqual(configured_user_roles("child"), {"handler", "sales"})

    def test_proxy_keeps_target_roles_without_operator_posts_or_claims(self):
        AppBusinessRoleAssignment.objects.create(employee_id="operator", role="manager")
        AppBusinessRoleAssignment.objects.create(employee_id="handler", role="handler")
        request = self.request(user="handler", actor="operator", admin=False)
        request.auth_token_claims = {"sub": "operator", "businessRoles": ["finance", "manager"]}
        request.auth_introspection = {"userId": "handler", "businessRoles": ["sales"]}
        self.assertEqual(configured_business_roles(request), {"handler", "sales"})
        self.assertEqual(json.loads(views.session(request).content)["businessRoles"], ["handler", "sales"])
        self.assertFalse(can_enter_order(self.request(user="unknown", actor="operator", admin=False)))
        self.assertTrue(can_enter_order(self.request(user="unknown", actor="operator", admin=True)))

    def test_non_admin_and_proxy_operator_cannot_edit_or_read_configuration(self):
        self.add_rule("admin", "employee", "operator")
        AppBusinessRoleAssignment.objects.create(employee_id="handler", role="handler")
        for method in ("get", "post"):
            request = self.request(method, {"items": [], "revision": "1", "orgRevision": "12", "businessRolePermissions": True}, user="handler", actor="operator", admin=False)
            self.assertEqual(views.permissions_collection(request).status_code, 403)
        self.assertEqual(AppBusinessRoleAssignment.objects.count(), 1)

    def test_proxy_order_scope_uses_target_identity_for_union_and_requested_role(self):
        AppBusinessRoleAssignment.objects.create(employee_id="handler", role="handler")
        ProductionOrder.objects.create(order_no="TARGET", title="目标订单", customer="客户", owner_id="handler")
        ProductionOrder.objects.create(order_no="ACTOR", title="操作者订单", customer="客户", owner_id="operator")
        for requested in (False, True):
            request = self.request(user="handler", actor="operator", admin=False)
            if requested:
                request.GET = {"role": "handler"}
            self.assertEqual(list(authorized_orders(request).values_list("order_no", flat=True)), ["TARGET"])

    def test_conflicts_and_invalid_targets_leave_all_posts_and_audit_untouched(self):
        original = AppBusinessRoleAssignment.objects.create(employee_id="sales", role="sales")
        cases = [({"revision": ""}, 400), ({"revision": "0"}, 409), ({"orgRevision": ""}, 400), ({"orgRevision": "11"}, 409)]
        for versions, status in cases:
            self.assertEqual(self.save([], **versions).status_code, status)
        for item in (self.rule("handler", "employee", "left"), self.rule("handler", "department", "999"), self.rule("finance", "employee", "sales")):
            self.assertEqual(self.save([item]).status_code, 400)
        self.assertEqual(list(AppBusinessRoleAssignment.objects.values_list("pk", flat=True)), [original.pk])
        self.assertEqual(AppConfigurationRevision.objects.get(key="permissions").revision, 1)
        self.assertFalse(AppBusinessRoleAudit.objects.exists())

    def test_legacy_admin_save_preserves_business_sources_and_legacy_role_write_conflicts(self):
        assignment = AppBusinessRoleAssignment.objects.create(employee_id="sales", role="sales")
        rule = self.add_rule("handler", "departmentSub", "2")
        self.assertEqual(self.save([], businessRolePermissions=False).status_code, 200)
        self.assertTrue(AppBusinessRoleAssignment.objects.filter(pk=assignment.pk).exists())
        self.assertTrue(AppPermissionRule.objects.filter(pk=rule.pk).exists())
        replace_business_roles([{"employeeId": "handler", "role": "handler"}], organization_snapshot=self.snapshot)
        self.assertEqual(self.save([], revision="2").status_code, 409)
        self.assertTrue(AppPermissionRule.objects.filter(pk=rule.pk).exists())

    def test_new_save_can_remove_legacy_assignment_and_audits_real_actor(self):
        AppBusinessRoleAssignment.objects.create(employee_id="sales", role="sales")
        self.add_rule("admin", "employee", "handler")
        request = self.request("post", {"items": [], "revision": "1", "orgRevision": "12", "businessRolePermissions": True}, user="handler", actor="operator", admin=False)
        result = views.permissions_collection(request)
        self.assertEqual(result.status_code, 200, result.content)
        self.assertFalse(AppBusinessRoleAssignment.objects.exists())
        self.assertEqual(AppBusinessRoleAudit.objects.get().actor_id, "operator")
        self.assertFalse(can_apply_order(self.request(user="sales", admin=False)))

    def test_scoped_handlers_are_selectable_and_excluded_handler_rejected(self):
        self.add_rule("sales", "employee", "sales")
        self.add_rule("handler", "departmentSub", "2")
        reference = lambda request, resource: {"items": self.employees}
        with patch("production_order_new_api.api.sales_records._crm_reference_json", side_effect=reference):
            result = order_applications(self.request(user="sales", admin=False))
        self.assertEqual(result.status_code, 200, result.content)
        self.assertEqual({row["userId"] for row in json.loads(result.content)["handlers"]}, {"handler", "child"})
        with patch("production_order_new_api.api.sales_records._employee_reference", return_value=self.employees[2]):
            result = order_applications(self.request("post", {"businessUserId": "child"}, user="sales", admin=False))
        self.assertEqual(result.status_code, 201, result.content)
        self.add_rule("handler", "excludedEmployee", "child")
        result = order_applications(self.request("post", {"businessUserId": "child"}, user="sales", admin=False))
        self.assertEqual(result.status_code, 400)

    def test_directory_failure_keeps_session_but_fails_closed_for_stage_actions(self):
        self.add_rule("handler", "departmentSub", "2")
        self.scope.side_effect = AuthOrgClientError("组织目录不可用")
        self.assertEqual(json.loads(views.session(self.request(user="child", admin=False)).content)["businessRoles"], [])
        result = order_applications(self.request(user="child", admin=False))
        self.assertEqual(result.status_code, 503)
        self.assertEqual(json.loads(views.session(self.request()).content)["businessRoles"], ["finance", "handler", "manager", "production", "sales"])
        self.assertTrue(can_enter_order(self.request()))
