import json
from unittest.mock import patch

from django.test import RequestFactory, TestCase

from .api import settings as settings_api
from .models import (
    AppBusinessRoleAssignment,
    AppBusinessRoleAudit,
    AppConfigurationRevision,
    AppPermissionRule,
)
from .permissions import get_user_app_permission


class BusinessRoleSystemAdministratorTests(TestCase):
    departments = [
        {"deptId": 1, "name": "总部", "parentDeptId": None},
        {"deptId": 2, "name": "销售部", "parentDeptId": 1},
    ]
    employees = [
        {
            "userId": "user-1",
            "rawName": "管理员甲",
            "status": "active",
            "accountStatus": "enabled",
        },
        {
            "userId": "user-2",
            "rawName": "成员乙",
            "status": "active",
            "accountStatus": "enabled",
        },
        {
            "userId": "user-3",
            "rawName": "成员丙",
            "status": "active",
            "accountStatus": "enabled",
        },
    ]

    def setUp(self):
        self.factory = RequestFactory()

    def request(self, method, payload=None):
        if method.lower() == "get":
            request = self.factory.get("/api/production-order-new/business-roles")
        else:
            request = self.factory.put(
                "/api/production-order-new/business-roles",
                data=json.dumps(payload or {}, ensure_ascii=False),
                content_type="application/json",
            )
        request.auth_user_id = "platform-admin"
        request.auth_user_name = "平台管理员"
        request.auth_actor_user_id = "platform-admin"
        request.auth_actor_name = "平台管理员"
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = True
        return request

    @staticmethod
    def payload(response):
        return json.loads(response.content.decode("utf-8"))

    def create_rule(self, scope_type, target_id, *, name, sort_order, created_by):
        return AppPermissionRule.objects.create(
            permission=AppPermissionRule.PERMISSION_ADMIN,
            scope_type=scope_type,
            target_id=target_id,
            target_name=name,
            sort_order=sort_order,
            created_by=created_by,
        )

    def snapshot(self):
        return (self.departments, self.employees, 27)

    def test_get_projects_only_direct_employee_rules_and_returns_versions(self):
        AppConfigurationRevision.objects.create(key="permissions", revision=4)
        AppBusinessRoleAssignment.objects.create(
            employee_id="user-2",
            employee_name="成员乙",
            role="sales",
        )
        self.create_rule(
            AppPermissionRule.SCOPE_EMPLOYEE,
            "user-1",
            name="管理员甲",
            sort_order=3,
            created_by="seed",
        )
        self.create_rule(
            AppPermissionRule.SCOPE_DEPARTMENT,
            "2",
            name="销售部",
            sort_order=9,
            created_by="seed",
        )

        with patch.object(settings_api, "get_auth_organization_snapshot", return_value=self.snapshot()):
            response = settings_api.business_roles(self.request("get"))

        self.assertEqual(response.status_code, 200)
        data = self.payload(response)
        self.assertTrue(data["ok"])
        self.assertEqual(data["permissionRevision"], "4")
        self.assertEqual(data["orgRevision"], 27)
        self.assertEqual(data["items"][0]["role"], "sales")
        self.assertEqual(data["systemAdministrators"], [{
            "employeeId": "user-1",
            "employeeName": "管理员甲",
        }])

    def test_combined_put_is_atomic_and_preserves_non_employee_rules_exactly(self):
        AppConfigurationRevision.objects.create(key="permissions", revision=6)
        AppBusinessRoleAssignment.objects.create(
            employee_id="user-1",
            employee_name="管理员甲",
            role="manager",
        )
        self.create_rule(
            AppPermissionRule.SCOPE_EMPLOYEE,
            "user-1",
            name="管理员甲",
            sort_order=1,
            created_by="old-admin-editor",
        )
        preserved = [
            self.create_rule(
                AppPermissionRule.SCOPE_DEPARTMENT,
                "2",
                name="销售部",
                sort_order=31,
                created_by="department-editor",
            ),
            self.create_rule(
                AppPermissionRule.SCOPE_DEPARTMENT_WITH_SUB,
                "1",
                name="总部",
                sort_order=32,
                created_by="subtree-editor",
            ),
            self.create_rule(
                AppPermissionRule.SCOPE_EXCLUDED_EMPLOYEE,
                "user-3",
                name="成员丙",
                sort_order=33,
                created_by="exclusion-editor",
            ),
        ]
        preserved_state = {
            rule.pk: (rule.created_by, rule.sort_order, rule.target_name)
            for rule in preserved
        }
        request = self.request("put", {
            "items": [{"employeeId": "user-2", "employeeName": "伪造姓名", "role": "finance"}],
            "systemAdministrators": [{"employeeId": "user-2", "employeeName": "伪造姓名"}],
            "permissionRevision": "6",
            "orgRevision": "27",
        })

        with patch.object(settings_api, "get_auth_organization_snapshot", return_value=self.snapshot()):
            response = settings_api.business_roles(request)

        self.assertEqual(response.status_code, 200, self.payload(response))
        data = self.payload(response)
        self.assertEqual(data["permissionRevision"], "7")
        self.assertEqual(data["systemAdministrators"], [{
            "employeeId": "user-2",
            "employeeName": "成员乙",
        }])
        assignment = AppBusinessRoleAssignment.objects.get()
        self.assertEqual((assignment.employee_id, assignment.employee_name, assignment.role), (
            "user-2", "成员乙", "finance",
        ))
        self.assertFalse(AppBusinessRoleAssignment.objects.filter(role="system-admin").exists())
        direct_rule = AppPermissionRule.objects.get(scope_type=AppPermissionRule.SCOPE_EMPLOYEE)
        self.assertEqual((direct_rule.target_id, direct_rule.target_name, direct_rule.created_by), (
            "user-2", "成员乙", "platform-admin",
        ))
        for pk, expected in preserved_state.items():
            rule = AppPermissionRule.objects.get(pk=pk)
            self.assertEqual((rule.created_by, rule.sort_order, rule.target_name), expected)
        self.assertEqual(AppConfigurationRevision.objects.get(key="permissions").revision, 7)
        self.assertEqual(AppBusinessRoleAudit.objects.count(), 1)
        self.assertEqual(get_user_app_permission("user-2"), "admin")

    def test_invalid_system_administrator_rolls_back_roles_audit_and_revision(self):
        AppConfigurationRevision.objects.create(key="permissions", revision=2)
        original_assignment = AppBusinessRoleAssignment.objects.create(
            employee_id="user-1",
            employee_name="管理员甲",
            role="sales",
            created_by="seed",
        )
        original_rule = self.create_rule(
            AppPermissionRule.SCOPE_EMPLOYEE,
            "user-1",
            name="管理员甲",
            sort_order=5,
            created_by="seed",
        )
        request = self.request("put", {
            "items": [{"employeeId": "user-2", "role": "finance"}],
            "systemAdministrators": [{"employeeId": "missing-user"}],
            "permissionRevision": "2",
            "orgRevision": "27",
        })

        with patch.object(settings_api, "get_auth_organization_snapshot", return_value=self.snapshot()):
            response = settings_api.business_roles(request)

        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.payload(response)["code"], "INVALID_SYSTEM_ADMINISTRATOR")
        self.assertEqual(list(AppBusinessRoleAssignment.objects.values_list("pk", flat=True)), [original_assignment.pk])
        self.assertEqual(list(AppPermissionRule.objects.values_list("pk", flat=True)), [original_rule.pk])
        self.assertEqual(AppBusinessRoleAudit.objects.count(), 0)
        self.assertEqual(AppConfigurationRevision.objects.get(key="permissions").revision, 2)

    def test_version_conflicts_do_not_change_either_configuration(self):
        AppConfigurationRevision.objects.create(key="permissions", revision=8)
        assignment = AppBusinessRoleAssignment.objects.create(
            employee_id="user-1",
            employee_name="管理员甲",
            role="sales",
        )
        rule = self.create_rule(
            AppPermissionRule.SCOPE_EMPLOYEE,
            "user-1",
            name="管理员甲",
            sort_order=0,
            created_by="seed",
        )
        cases = [
            ({"permissionRevision": "8"}, 400, "ORG_REVISION_REQUIRED"),
            ({"permissionRevision": "8", "orgRevision": "26"}, 409, "ORG_REVISION_CONFLICT"),
            ({"orgRevision": "27"}, 400, "REVISION_REQUIRED"),
            ({"permissionRevision": "7", "orgRevision": "27"}, 409, "REVISION_CONFLICT"),
        ]
        for versions, status, code in cases:
            with self.subTest(code=code):
                request = self.request("put", {
                    "items": [{"employeeId": "user-2", "role": "finance"}],
                    "systemAdministrators": [{"employeeId": "user-2"}],
                    **versions,
                })
                with patch.object(settings_api, "get_auth_organization_snapshot", return_value=self.snapshot()):
                    response = settings_api.business_roles(request)
                self.assertEqual(response.status_code, status)
                self.assertEqual(self.payload(response)["code"], code)
                self.assertEqual(list(AppBusinessRoleAssignment.objects.values_list("pk", flat=True)), [assignment.pk])
                self.assertEqual(list(AppPermissionRule.objects.values_list("pk", flat=True)), [rule.pk])
                self.assertEqual(AppBusinessRoleAudit.objects.count(), 0)
                self.assertEqual(AppConfigurationRevision.objects.get(key="permissions").revision, 8)

    def test_legacy_put_updates_roles_without_touching_permission_rules(self):
        AppConfigurationRevision.objects.create(key="permissions", revision=5)
        direct = self.create_rule(
            AppPermissionRule.SCOPE_EMPLOYEE,
            "user-1",
            name="管理员甲",
            sort_order=4,
            created_by="permission-editor",
        )
        request = self.request("put", {
            "items": [{"employeeId": "user-3", "role": "handler"}],
        })

        with patch.object(settings_api, "get_auth_organization_snapshot", return_value=self.snapshot()):
            response = settings_api.business_roles(request)

        self.assertEqual(response.status_code, 200)
        data = self.payload(response)
        self.assertEqual(data["permissionRevision"], "6")
        self.assertEqual(data["systemAdministrators"], [{
            "employeeId": "user-1",
            "employeeName": "管理员甲",
        }])
        direct.refresh_from_db()
        self.assertEqual((direct.created_by, direct.sort_order), ("permission-editor", 4))
        assignment = AppBusinessRoleAssignment.objects.get()
        self.assertEqual((assignment.employee_id, assignment.role), ("user-3", "handler"))
