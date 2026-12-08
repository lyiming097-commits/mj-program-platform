import json
from unittest.mock import patch

from django.test import RequestFactory, TestCase
from django.utils import timezone

from .api_utils import ApiError, current_user, permission_codes, require_any_permission, require_permission
from .models import Permission, Role, RoleAssignmentConfig, RoleAssignmentRule
from .role_assignments import ROLE_NOTES, fixed_roles
from .serializers import user_out
from .views_admin import role_assignments, roles


class MallAdministratorPermissionTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()

    def request(self, user_id="mall-admin"):
        request = self.factory.get("/auth/me")
        request.auth_user_id = user_id
        request.auth_user_name = user_id
        request.auth_can_use_system_admin = False
        return request

    def test_mall_admin_has_all_permissions_even_when_role_grants_are_incomplete(self):
        request = self.request()
        user = current_user(request)
        role = Role.objects.get(code="admin")
        role.permissions.clear()
        user.roles.add(role)
        Permission.objects.create(code="future.feature", name="新增功能权限")

        self.assertFalse(user.can_use_system_admin)
        granted = set(permission_codes(user))
        self.assertIn("*", granted)
        self.assertTrue(set(Permission.objects.values_list("code", flat=True)) <= granted)
        self.assertEqual(require_permission(request, "future.feature").id, user.id)
        self.assertEqual(require_any_permission(request, "future.feature").id, user.id)
        serialized = user_out(user)
        self.assertEqual(set(serialized["permissions"]), granted)
        self.assertIn("product.cost.view", serialized["field_permissions"])
        self.assertFalse(serialized["can_use_system_admin"])

    def test_other_roles_do_not_gain_mall_administrator_permissions(self):
        for role_code in ("salesperson", "project_manager", "product_manager"):
            with self.subTest(role=role_code):
                request = self.request(role_code)
                user = current_user(request)
                user.roles.set([Role.objects.get(code=role_code)])
                self.assertNotIn("*", permission_codes(user))
                self.assertNotIn("*", user_out(user)["permissions"])
                with self.assertRaises(ApiError):
                    require_permission(request, "system.menu")
                with self.assertRaises(ApiError):
                    require_any_permission(request, "system.menu", "audit.menu")

    def test_assigned_admin_uses_proxy_target_roles_and_exclusion_revokes_full_access(self):
        user = current_user(self.request())
        user.department_ids = ["dept-1"]
        user.department_ancestor_ids = ["dept-1"]
        user.org_synced_at = timezone.now()
        user.save(update_fields=["department_ids", "department_ancestor_ids", "org_synced_at"])
        RoleAssignmentConfig.objects.update_or_create(key="default", defaults={"configured": True})
        role = Role.objects.get(code="admin")
        RoleAssignmentRule.objects.create(
            role=role, scope_type=RoleAssignmentRule.SCOPE_DEPARTMENT_WITH_SUB,
            target_id="dept-1", target_name="管理部门",
        )
        proxy = self.request()
        proxy.auth_is_proxy = True
        proxy.auth_actor_user_id = "operator"
        self.assertEqual(require_permission(proxy, "system.menu").id, user.id)
        self.assertIn("*", user_out(current_user(proxy))["permissions"])
        RoleAssignmentRule.objects.create(
            role=role, scope_type=RoleAssignmentRule.SCOPE_EXCLUDED_EMPLOYEE,
            target_id=user.auth_user_id, target_name="排除员工",
        )
        with self.assertRaises(ApiError):
            require_permission(proxy, "system.menu")
        self.assertNotIn("*", user_out(current_user(proxy))["permissions"])

        ordinary_proxy = self.request("ordinary-target")
        target = current_user(ordinary_proxy)
        target.org_synced_at = timezone.now()
        target.save(update_fields=["org_synced_at"])
        ordinary_proxy.auth_is_proxy = True
        ordinary_proxy.auth_actor_user_id = "mall-admin"
        with self.assertRaises(ApiError):
            require_permission(ordinary_proxy, "system.menu")


class StaleRoleAssignmentTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.config, _ = RoleAssignmentConfig.objects.update_or_create(
            key="default",
            defaults={"configured": True, "revision": 0},
        )
        self.admin_role = Role.objects.get(code="admin")
        self.salesperson_role = Role.objects.get(code="salesperson")

    def request(self, payload):
        request = self.factory.put(
            "/roles/assignments",
            data=json.dumps(payload),
            content_type="application/json",
        )
        request.auth_user_id = "admin-user"
        request.auth_user_name = "admin-user"
        request.auth_can_use_system_admin = True
        return request

    def admin_get(self, path):
        request = self.factory.get(path)
        request.auth_user_id = "admin-user"
        request.auth_user_name = "admin-user"
        request.auth_can_use_system_admin = True
        return request

    def test_role_descriptions_share_the_current_fixed_notes(self):
        assignment_notes = {item["code"]: item["note"] for item in fixed_roles()}
        self.assertEqual(assignment_notes, ROLE_NOTES)

        response = roles(self.admin_get("/roles"))
        self.assertEqual(response.status_code, 200)
        role_descriptions = {
            item["code"]: item["description"]
            for item in json.loads(response.content)["data"]
            if item["code"] in ROLE_NOTES
        }
        self.assertEqual(role_descriptions, ROLE_NOTES)
        self.assertNotIn("审核方案版本", role_descriptions["project_manager"])
        self.assertIn("自己创建的临时商品", role_descriptions["salesperson"])
        self.assertIn("全部临时商品", role_descriptions["product_manager"])

    def stale_rule(self):
        return RoleAssignmentRule.objects.create(
            role=self.salesperson_role,
            scope_type=RoleAssignmentRule.SCOPE_EMPLOYEE,
            target_id="departed-user",
            target_name="离职员工",
        )

    @patch("maijie_mall_api.views_admin.organization_snapshot")
    def test_save_discards_existing_employee_rule_that_is_no_longer_active(self, snapshot_mock):
        self.stale_rule()
        snapshot_mock.return_value = (
            [],
            [{"userId": "active-user", "name": "郑婷"}],
            9,
        )

        response = role_assignments(self.request({
            "items": [
                {
                    "roleCode": "salesperson",
                    "scopeType": "employee",
                    "targetId": "departed-user",
                    "targetName": "离职员工",
                },
                {
                    "roleCode": "admin",
                    "scopeType": "employee",
                    "targetId": "active-user",
                    "targetName": "郑婷",
                },
            ],
            "revision": 0,
            "orgRevision": 9,
        }))

        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content)
        self.assertEqual(payload["data"]["discardedStaleRuleCount"], 1)
        self.assertIn("已移除 1 条失效人员授权", payload["message"])
        self.assertFalse(RoleAssignmentRule.objects.filter(target_id="departed-user").exists())
        self.assertTrue(RoleAssignmentRule.objects.filter(
            role=self.admin_role,
            scope_type=RoleAssignmentRule.SCOPE_EMPLOYEE,
            target_id="active-user",
            target_name="郑婷",
        ).exists())

    @patch("maijie_mall_api.views_admin.organization_snapshot")
    def test_save_still_rejects_new_rule_for_inactive_employee(self, snapshot_mock):
        self.stale_rule()
        snapshot_mock.return_value = ([], [], 9)

        response = role_assignments(self.request({
            "items": [
                {
                    "roleCode": "salesperson",
                    "scopeType": "employee",
                    "targetId": "departed-user",
                },
                {
                    "roleCode": "admin",
                    "scopeType": "employee",
                    "targetId": "departed-user",
                },
            ],
            "revision": 0,
            "orgRevision": 9,
        }))

        self.assertEqual(response.status_code, 422)
        payload = json.loads(response.content)
        self.assertEqual(payload["code"], "VALIDATION_ERROR")
        self.assertIn("departed-user", payload["detail"])
        self.assertTrue(RoleAssignmentRule.objects.filter(
            role=self.salesperson_role,
            target_id="departed-user",
        ).exists())
