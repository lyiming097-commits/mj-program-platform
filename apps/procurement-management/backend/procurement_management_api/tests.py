from __future__ import annotations

import json
from unittest.mock import patch

from django.db import connection
from django.http import JsonResponse
from django.test import RequestFactory, TestCase, override_settings

from . import permissions, views
from .models import AppConfigurationRevision, AppPermissionRule
from .org_client import AuthOrgClientError
from .platform import SameOriginWriteMiddleware


class AppPlatformTests(TestCase):
    def test_health_endpoints_are_public(self):
        for path in (
            "/api/health/",
            "/api/health/live",
            "/api/health/ready",
            "/api/procurement-management/health/",
            "/api/procurement-management/health/live",
            "/api/procurement-management/health/ready",
        ):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.json()["ok"])

    def test_readiness_reports_database_failure(self):
        with patch("procurement_management_api.views.connection.cursor", side_effect=RuntimeError("database unavailable")):
            response = self.client.get("/api/procurement-management/health/ready")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["code"], "DATABASE_UNAVAILABLE")

    def test_unknown_app_routes_are_not_available_without_auth(self):
        response = self.client.get("/api/procurement-management/unused-route")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["code"], "MISSING_AUTH_TOKEN")

    def test_cross_origin_write_is_blocked(self):
        middleware = SameOriginWriteMiddleware(lambda _request: JsonResponse({"ok": True}))
        request = RequestFactory().post(
            "/api/procurement-management/session/",
            HTTP_HOST="platform.example.test",
            HTTP_ORIGIN="https://other.example.test",
            HTTP_SEC_FETCH_SITE="cross-site",
        )
        response = middleware(request)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(json.loads(response.content)["code"], "CROSS_ORIGIN_WRITE_BLOCKED")

    @override_settings(CSRF_TRUSTED_ORIGINS=["https://oa.hzmaijie.com:4433"], ALLOWED_HOSTS=["oa.hzmaijie.com"])
    def test_configured_public_origin_write_is_allowed_behind_http_gateway(self):
        middleware = SameOriginWriteMiddleware(lambda _request: JsonResponse({"ok": True}))
        request = RequestFactory().post(
            "/api/procurement-management/session/",
            HTTP_HOST="oa.hzmaijie.com:4433",
            HTTP_ORIGIN="https://oa.hzmaijie.com:4433",
            HTTP_SEC_FETCH_SITE="same-origin",
        )
        self.assertEqual(middleware(request).status_code, 200)


class AppPermissionTests(TestCase):
    departments = [
        {"deptId": 1, "name": "总部", "parentDeptId": None},
        {"deptId": 2, "name": "研发部", "parentDeptId": 1},
    ]
    employees = [
        {"userId": "user-1", "name": "管理员甲", "rawName": "管理员甲", "status": "在职", "accountStatus": "启用", "departments": [{"deptId": 2, "name": "研发部"}]},
        {"userId": "user-2", "name": "成员乙", "rawName": "成员乙", "status": "在职", "accountStatus": "启用", "departments": [{"deptId": 2, "name": "研发部"}]},
    ]

    def setUp(self):
        self.factory = RequestFactory()

    def request(self, method: str, path: str, payload: dict | None = None, *, user_id: str = "system-admin", system_admin: bool = True):
        if method.lower() == "get":
            request = self.factory.get(path)
        else:
            request = self.factory.post(path, data=json.dumps(payload or {}, ensure_ascii=False), content_type="application/json")
        request.auth_user_id = user_id
        request.auth_user_name = user_id
        request.auth_actor_user_id = user_id
        request.auth_actor_name = user_id
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = system_admin
        return request

    @staticmethod
    def payload(response) -> dict:
        return json.loads(response.content.decode("utf-8"))

    def create_rule(self, *, scope_type="employee", target_id="user-1", target_name="管理员甲"):
        return AppPermissionRule.objects.create(permission="admin", scope_type=scope_type, target_id=target_id, target_name=target_name)

    def test_session_exposes_system_and_assigned_admin_permissions(self):
        response = views.session(self.request("get", "/api/procurement-management/session/"))
        self.assertTrue(self.payload(response)["canManageApp"])
        self.create_rule()
        response = views.session(self.request("get", "/api/procurement-management/session/", user_id="user-1", system_admin=False))
        self.assertEqual(self.payload(response)["appPermission"], "admin")
        self.assertTrue(self.payload(response)["canManageApp"])

    def test_regular_user_cannot_read_permission_configuration(self):
        response = views.permissions_collection(self.request("get", "/api/procurement-management/permissions", user_id="regular", system_admin=False))
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.payload(response)["code"], "APP_ADMIN_REQUIRED")

    def test_system_admin_can_bootstrap_and_assigned_admin_can_read_rules(self):
        response = views.permissions_collection(self.request("get", "/api/procurement-management/permissions"))
        self.assertEqual(self.payload(response), {"items": [], "revision": "1"})
        self.create_rule()
        response = views.permissions_collection(self.request("get", "/api/procurement-management/permissions", user_id="user-1", system_admin=False))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.payload(response)["items"][0]["permission"], "admin")

    def test_directory_uses_auth_snapshot_contract(self):
        with patch.object(views, "get_auth_organization_snapshot", return_value=(self.departments, self.employees, 11)):
            response = views.permission_directory(self.request("get", "/api/procurement-management/permissions/directory"))
        data = self.payload(response)
        self.assertEqual(data["directorySource"], "auth")
        self.assertEqual(data["orgRevision"], 11)
        self.assertEqual(data["departments"][0]["children"][0]["deptId"], 2)
        self.assertEqual([item["userId"] for item in data["employees"]], ["user-1", "user-2"])

    def test_post_atomically_replaces_rules_and_advances_revision(self):
        request = self.request("post", "/api/procurement-management/permissions", {
            "revision": "1",
            "orgRevision": "11",
            "items": [{"permission": "admin", "scopeType": "employee", "targetId": "user-1", "targetName": "伪造名称", "sortOrder": 3}],
        })
        with patch.object(views, "get_auth_organization_snapshot", return_value=(self.departments, self.employees, 11)):
            response = views.permissions_collection(request)
        self.assertEqual(response.status_code, 200, self.payload(response))
        data = self.payload(response)
        self.assertEqual(data["revision"], "2")
        self.assertEqual(data["items"][0]["targetName"], "管理员甲")
        self.assertEqual(AppConfigurationRevision.objects.get(key="permissions").revision, 2)

    def test_org_failure_is_reported_and_session_fails_closed(self):
        with patch.object(views, "get_auth_organization_snapshot", side_effect=AuthOrgClientError("组织服务不可用", 503)):
            response = views.permission_directory(self.request("get", "/api/procurement-management/permissions/directory"))
        self.assertEqual(response.status_code, 503)
        self.assertEqual(self.payload(response)["code"], "AUTH_ORG_UNAVAILABLE")
        self.create_rule(scope_type="department", target_id="2", target_name="研发部")
        with patch.object(permissions, "get_auth_user_department_scope", side_effect=AuthOrgClientError("组织服务不可用", 503)):
            response = views.session(self.request("get", "/api/procurement-management/session/", user_id="user-2", system_admin=False))
        self.assertFalse(self.payload(response)["canManageApp"])


class AppOrgClientTests(TestCase):
    def test_user_department_scope_includes_department_ancestors(self):
        from . import org_client

        with patch.object(org_client, "_post", return_value={"ok": True, "orgRevision": 9, "items": [{"userId": "user-1", "matchesFilters": True, "departmentIds": [2], "departments": [{"deptId": 2, "departmentPath": [{"deptId": 1}, {"deptId": 2}]}]}]}):
            scope = org_client.get_auth_user_department_scope("user-1")
        self.assertEqual(scope["directDepartmentIds"], {"2"})
        self.assertEqual(scope["ancestorDepartmentIds"], {"1", "2"})
