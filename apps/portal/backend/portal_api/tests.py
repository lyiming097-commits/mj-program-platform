import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.http import JsonResponse
from django.test import RequestFactory, TestCase
from django.urls import Resolver404, resolve

from portal_api.auth import AUTH_COOKIE_NAME, AuthIntrospectionError, PortalAuthMiddleware
from portal_api.manifest_registry import AppRegistryError
from portal_api.manifest_registry import sync_manifest_modules
from portal_api.models import PortalModule
from portal_api.views import portal_modules, portal_session


class PortalModuleTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.registry_path = Path(self.temp_dir.name) / "apps.json"
        self.registry = {
            "schemaVersion": 1,
            "revision": "a" * 64,
            "apps": [
                {
                    "id": "active-app",
                    "name": "启用模块",
                    "description": "启用",
                    "icon": "Globe",
                    "status": "active",
                    "order": 1,
                    "portal": {"visible": True, "path": "/active-app/"},
                },
                {
                    "id": "disabled-app",
                    "name": "停用标记模块",
                    "description": "由模块自己判断访问",
                    "icon": "Lock",
                    "status": "disabled",
                    "order": 2,
                    "portal": {"visible": True, "path": "/disabled-app/"},
                },
            ],
            "authServices": [],
        }
        self._write_registry()
        self.env_patch = patch.dict(os.environ, {"APP_REGISTRY_FILE": str(self.registry_path)}, clear=False)
        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)
        sync_manifest_modules(force=True)

    def _write_registry(self):
        self.registry_path.write_text(json.dumps(self.registry, ensure_ascii=False), encoding="utf-8")

    def test_all_registered_modules_are_returned_without_portal_access_rules(self):
        request = self.factory.get("/api/portal/modules")
        response = portal_modules(request)
        payload = json.loads(response.content)
        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["id"] for item in payload["items"]], ["active-app", "disabled-app"])
        self.assertNotIn("visibility", payload["items"][0])

    def test_manifest_controls_module_metadata(self):
        module = PortalModule.objects.get(module_id="active-app")
        self.assertEqual(module.label, "启用模块")
        self.assertEqual(module.icon, "Globe")

        self.registry["revision"] = "b" * 64
        self.registry["apps"][0]["name"] = "新名称"
        self.registry["apps"][0]["icon"] = "Boxes"
        self._write_registry()
        sync_manifest_modules()
        module.refresh_from_db()
        self.assertEqual(module.label, "新名称")
        self.assertEqual(module.icon, "Boxes")

    def test_removed_manifest_module_is_not_returned(self):
        self.registry["revision"] = "c" * 64
        self.registry["apps"] = self.registry["apps"][:1]
        self._write_registry()
        response = portal_modules(self.factory.get("/api/portal/modules"))
        payload = json.loads(response.content)
        self.assertEqual([item["id"] for item in payload["items"]], ["active-app"])

    def test_portal_session_returns_canonical_admin_capabilities(self):
        request = self.factory.get("/api/portal/session")
        request.portal_user_id = "admin"
        request.portal_actor_user_id = "admin"
        request.portal_is_proxy = False
        request.portal_auth_claims = {}
        request.portal_auth_introspection = {
            "isSystemAdmin": True,
            "isFullAccessUser": True,
            "canUseSystemAdmin": True,
            "canSwitchProxy": False,
        }
        payload = json.loads(portal_session(request).content)
        self.assertTrue(payload["isSystemAdmin"])
        self.assertTrue(payload["canUseSystemAdmin"])
        self.assertFalse(payload["canSwitchProxy"])

    def test_removed_portal_permission_routes_do_not_resolve(self):
        with self.assertRaises(Resolver404):
            resolve("/api/portal/modules/admin/access")


class PortalModelTests(TestCase):
    def test_portal_access_table_is_not_part_of_current_models(self):
        field_names = {field.name for field in PortalModule._meta.fields}
        self.assertNotIn("visibility", field_names)


class PortalRuntimeSecurityTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()

    @patch("portal_api.auth.introspect_auth_token")
    def test_stale_introspection_failure_does_not_delete_current_cookie(self, introspect_mock):
        introspect_mock.side_effect = AuthIntrospectionError(
            "Session revoked",
            401,
            code="AUTH_SESSION_REVOKED",
        )
        self.client.cookies[AUTH_COOKIE_NAME] = "stale-token"
        response = self.client.get("/api/portal/session")
        self.assertEqual(response.status_code, 401)
        self.assertNotIn(AUTH_COOKIE_NAME, response.cookies)

    def test_cross_site_portal_write_is_rejected(self):
        response = self.client.post(
            "/api/portal/future-write",
            content_type="application/json",
            HTTP_ORIGIN="https://subdomain.example.com",
            HTTP_SEC_FETCH_SITE="same-site",
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["code"], "CROSS_ORIGIN_WRITE_BLOCKED")

    @patch("portal_api.auth.introspect_auth_token")
    def test_non_object_claims_return_a_controlled_auth_error(self, introspect_mock):
        introspect_mock.return_value = {
            "ok": True,
            "userId": "portal-user",
            "claims": [],
            "requestId": "auth-request-1",
        }
        request = self.factory.get(
            "/api/portal/session",
            HTTP_AUTHORIZATION="Bearer test-token",
            HTTP_X_REQUEST_ID="incoming-request-1",
        )

        response = PortalAuthMiddleware(lambda _request: JsonResponse({"ok": True}))(request)
        payload = json.loads(response.content)

        self.assertEqual(response.status_code, 401)
        self.assertEqual(payload["code"], "INVALID_AUTH_RESPONSE")
        self.assertEqual(payload["requestId"], "auth-request-1")
        introspect_mock.assert_called_once_with("test-token", request_id="incoming-request-1")

    @patch("portal_api.health.introspect_auth_token")
    @patch("portal_api.health._introspection_secret", return_value="configured-secret")
    @patch("portal_api.health.sync_manifest_modules")
    def test_portal_readiness_checks_database_registry_and_auth(
        self,
        _sync_registry,
        _secret,
        introspect_mock,
    ):
        introspect_mock.side_effect = AuthIntrospectionError(
            "Invalid token",
            401,
            code="INVALID_AUTH_TOKEN",
        )
        response = self.client.get("/api/health/")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(all(response.json()["checks"].values()))

    @patch("portal_api.health.introspect_auth_token")
    @patch("portal_api.health._introspection_secret", return_value="configured-secret")
    @patch("portal_api.health.sync_manifest_modules", side_effect=AppRegistryError("missing"))
    def test_portal_readiness_fails_when_registry_is_unavailable(
        self,
        _sync_registry,
        _secret,
        introspect_mock,
    ):
        introspect_mock.side_effect = AuthIntrospectionError("Invalid token", 401, code="INVALID_AUTH_TOKEN")
        response = self.client.get("/api/health/")
        self.assertEqual(response.status_code, 503)
        self.assertFalse(response.json()["checks"]["registry"])


class ProductionSchedulingAdmissionTests(TestCase):
    def test_modules_follow_effective_whitelist_and_never_cache_identity(self):
        PortalModule.objects.create(module_id='production-scheduling', label='生产排程',
            path='/production-scheduling/', icon='CalendarDays', is_registered=True)
        PortalModule.objects.create(module_id='procurement-management', label='采购',
            path='/procurement-management/', is_registered=True)
        for admission, proxy in [(True,False),(False,False),(False,True),(True,True),(None,False)]:
            with self.subTest(admission=admission,proxy=proxy), patch('portal_api.views.sync_manifest_modules'):
                request=RequestFactory().get('/api/portal/modules')
                request.portal_auth_introspection={'canUseSystemAdmin':admission,'canManageApp':True,'isSystemAdmin':True}
                request.portal_is_proxy=proxy
                payload=portal_modules(request)
                ids=[row['id'] for row in json.loads(payload.content)['items']]
                self.assertEqual('production-scheduling' in ids,admission is True)
                self.assertIn('procurement-management',ids)
                self.assertEqual(payload['Cache-Control'],'private, no-store')
