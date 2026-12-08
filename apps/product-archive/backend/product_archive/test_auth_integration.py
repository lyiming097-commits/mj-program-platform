import json
from unittest.mock import patch

from django.http import JsonResponse
from django.test import RequestFactory, TestCase, override_settings

from product_identity.middleware import AuthTokenMiddleware
from product_identity.introspection import AuthIntrospectionError
from product_identity.security import SameOriginWriteMiddleware

from . import views
from .models import ProductArchiveCategoryTree, ProductArchiveFieldPermissionGroup
from .test_support import set_business_identity


class ProductArchiveAuthIntegrationTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        ProductArchiveCategoryTree.objects.create(
            key="default",
            items=[{"id": "DOMAIN-1", "name": "自制设备", "children": []}],
        )

    @staticmethod
    def response_json(response):
        return json.loads(response.content.decode("utf-8"))

    def test_missing_identity_never_gets_implicit_admin(self):
        request = self.factory.get("/api/product-archive/product-field-permissions/")
        self.assertFalse(views.request_is_product_archive_admin(request))

    def test_auth_system_admin_uses_only_can_use_system_admin(self):
        request = self.factory.get("/api/product-archive/product-field-permissions/")
        request.auth_user_id = "U-SYSTEM"
        request.auth_is_system_admin = True
        request.auth_can_use_system_admin = False
        request.auth_department_ids = set()
        self.assertFalse(views.request_is_product_archive_admin(request))

        request.auth_can_use_system_admin = True
        self.assertTrue(views.request_is_product_archive_admin(request))

    def test_proxy_inherits_target_product_archive_system_admin_group(self):
        ProductArchiveFieldPermissionGroup.objects.create(
            name=views.PRODUCT_ARCHIVE_SYSTEM_ADMIN_GROUP_NAME,
            scopes={"employees": [{"id": "U-TARGET", "name": "目标用户"}]},
            field_permissions={},
        )
        request = set_business_identity(
            self.factory.get("/api/product-archive/product-field-permissions/"),
            "U-TARGET",
        )
        request.auth_is_proxy = True
        self.assertTrue(views.request_is_product_archive_admin(request))
        self.assertTrue(views.product_field_permission_payload(request)["canManage"])

    def test_role_scope_is_ignored_but_department_and_employee_scopes_work(self):
        ProductArchiveFieldPermissionGroup.objects.create(
            name="旧角色范围",
            scopes={"roles": [{"id": "ROLE-1", "name": "旧角色"}]},
            field_permissions={"name": "edit"},
        )
        ProductArchiveFieldPermissionGroup.objects.create(
            name="部门范围",
            scopes={"departments": [{"id": "1001", "name": "产品部"}]},
            field_permissions={"name": "readonly"},
        )
        ProductArchiveFieldPermissionGroup.objects.create(
            name="人员范围",
            scopes={"employees": [{"id": "U-001", "name": "成员"}]},
            field_permissions={"model": "edit"},
        )
        request = set_business_identity(
            self.factory.get("/api/product-archive/product-field-permissions/"),
            "U-001",
            {"1001"},
        )
        payload = self.response_json(views.product_field_permissions(request))
        self.assertEqual(payload["effective"]["name"], "readonly")
        self.assertEqual(payload["effective"]["model"], "edit")

    @patch("product_archive.views.get_auth_departments_snapshot")
    def test_department_scope_with_sub_departments_matches_descendant(self, get_departments):
        get_departments.return_value = (
            [
                {"deptId": "1001", "parentDeptId": None, "name": "产品部"},
                {"deptId": "1002", "parentDeptId": "1001", "name": "产品一组"},
            ],
            31,
        )
        ProductArchiveFieldPermissionGroup.objects.create(
            name="含下级部门范围",
            scopes={"departments": [{"id": "1001", "name": "产品部", "includeSubDepartments": True}]},
            field_permissions={"name": "readonly"},
        )
        request = set_business_identity(
            self.factory.get("/api/product-archive/product-field-permissions/"),
            "U-CHILD",
            {"1002"},
        )
        payload = self.response_json(views.product_field_permissions(request))
        self.assertEqual(payload["effective"]["name"], "readonly")
        self.assertEqual(get_departments.call_count, 1)

    @patch("product_archive.views.get_auth_organization_snapshot")
    def test_permission_directory_comes_from_one_auth_revision(self, get_snapshot):
        get_snapshot.return_value = (
            [{"deptId": 1001, "parentDeptId": None, "name": "产品部", "pinyinInitials": "cpb"}],
            [{"userId": "U-001", "name": "成员", "pinyinInitials": "cy", "departments": []}],
            23,
        )
        request = self.factory.get("/api/product-archive/product-field-permissions/directory/")
        request.auth_user_id = "U-SYSTEM"
        request.auth_can_use_system_admin = True
        response = views.product_field_permission_directory(request)
        payload = self.response_json(response)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["orgRevision"], 23)
        self.assertEqual(payload["departments"][0]["pinyinInitials"], "cpb")
        self.assertEqual(payload["employees"][0]["pinyinInitials"], "cy")
        self.assertNotIn("roles", payload)

    @patch("product_identity.middleware.introspect_auth_token")
    def test_middleware_uses_only_auth_system_admin_capability(self, introspect):
        introspect.return_value = {
            "ok": True,
            "userId": "U-TARGET",
            "name": "目标用户",
            "actorUserId": "U-ACTOR",
            "actorName": "实际用户",
            "isProxying": True,
            "isSystemAdmin": True,
            "canUseSystemAdmin": False,
        }
        captured = {}

        def get_response(request):
            captured["request"] = request
            return JsonResponse({"ok": True})

        middleware = AuthTokenMiddleware(get_response)
        request = self.factory.get("/api/product-archive/bootstrap/", HTTP_COOKIE="mj_auth_token=token")
        response = middleware(request)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(captured["request"].auth_is_proxy)
        self.assertFalse(captured["request"].auth_is_system_admin)
        self.assertFalse(captured["request"].auth_can_use_system_admin)

    def test_api_without_auth_token_is_rejected(self):
        middleware = AuthTokenMiddleware(lambda _request: JsonResponse({"ok": True}))
        response = middleware(self.factory.get("/api/product-archive/bootstrap/"))
        self.assertEqual(response.status_code, 401)

    @patch("product_identity.middleware.introspect_auth_token")
    def test_request_id_and_auth_error_contract_are_preserved(self, introspect):
        introspect.side_effect = AuthIntrospectionError(
            "auth unavailable",
            503,
            code="AUTH_SERVICE_UNAVAILABLE",
            request_id="auth-request-1",
        )
        request = self.factory.get(
            "/api/product-archive/bootstrap/",
            HTTP_AUTHORIZATION="Bearer test-token",
            HTTP_X_REQUEST_ID="incoming-request-1",
        )

        response = AuthTokenMiddleware(lambda _request: JsonResponse({"ok": True}))(request)
        payload = self.response_json(response)

        self.assertEqual(response.status_code, 503)
        self.assertEqual(payload["code"], "AUTH_SERVICE_UNAVAILABLE")
        self.assertEqual(payload["requestId"], "auth-request-1")
        introspect.assert_called_once_with("test-token", request_id="incoming-request-1")

    def test_cross_site_write_is_rejected(self):
        middleware = SameOriginWriteMiddleware(lambda _request: JsonResponse({"ok": True}))
        response = middleware(self.factory.put(
            "/api/product-archive/product-field-permissions/",
            data="{}",
            content_type="application/json",
            HTTP_ORIGIN="https://other.example.com",
            HTTP_SEC_FETCH_SITE="same-site",
        ))
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.response_json(response)["code"], "CROSS_ORIGIN_WRITE_BLOCKED")

    @override_settings(
        ALLOWED_HOSTS=["testserver", "oa.hzmaijie.com"],
        CSRF_TRUSTED_ORIGINS=["https://oa.hzmaijie.com"],
    )
    def test_public_https_origin_is_allowed_behind_http_gateway(self):
        middleware = SameOriginWriteMiddleware(lambda _request: JsonResponse({"ok": True}))
        response = middleware(self.factory.put(
            "/api/product-archive/product-field-permissions/",
            data="{}",
            content_type="application/json",
            HTTP_HOST="oa.hzmaijie.com",
            HTTP_ORIGIN="https://oa.hzmaijie.com",
            HTTP_SEC_FETCH_SITE="same-origin",
        ))
        self.assertEqual(response.status_code, 200)

    def test_system_admin_group_cannot_be_removed_disabled_or_downgraded(self):
        def save(groups):
            request = self.factory.put(
                "/api/product-archive/product-field-permissions/",
                data=json.dumps({
                    "revision": views.configuration_revision_value(views.PRODUCT_PERMISSION_CONFIGURATION_KEY),
                    "fields": [],
                    "groups": groups,
                    "confirmEmptyGroups": True,
                }),
                content_type="application/json",
            )
            request.auth_user_id = "U-SYSTEM"
            request.auth_can_use_system_admin = True
            return views.product_field_permissions(request)

        system_group = {
            "name": views.PRODUCT_ARCHIVE_SYSTEM_ADMIN_GROUP_NAME,
            "enabled": True,
            "scopes": {},
            "fieldPermissions": {"name": "hidden"},
        }
        response = save([system_group])
        self.assertEqual(response.status_code, 200, self.response_json(response))
        stored = ProductArchiveFieldPermissionGroup.objects.get(
            name=views.PRODUCT_ARCHIVE_SYSTEM_ADMIN_GROUP_NAME,
        )
        self.assertEqual(stored.field_permissions["name"], "edit")

        self.assertEqual(save([]).status_code, 400)
        self.assertEqual(save([{**system_group, "enabled": False}]).status_code, 400)
        self.assertTrue(ProductArchiveFieldPermissionGroup.objects.filter(
            name=views.PRODUCT_ARCHIVE_SYSTEM_ADMIN_GROUP_NAME,
            enabled=True,
        ).exists())
