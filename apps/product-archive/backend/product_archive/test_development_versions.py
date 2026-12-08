import importlib
import json
from io import BytesIO
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from django.apps import apps
from django.test import Client, TransactionTestCase
from django.utils import timezone

from . import development_versions as api, views
from .development_version_fields import DEVELOPMENT_VERSION_FIELD_KEYS
from .models import ProductArchiveProduct, ProductArchiveFieldPermissionGroup, ProductArchiveDomainFieldConfig, ProductArchiveConfigurationRevision
from .test_support import AdminRequestFactory, set_business_identity


class Upstream(BytesIO):
    def __init__(self, body, headers=None):
        super().__init__(json.dumps(body).encode() if isinstance(body, dict) else body)
        self.headers = headers or {}


class DevelopmentVersionTests(TransactionTestCase):
    # StreamingResponse.close() emits request_finished and may close the real
    # PostgreSQL connection; avoid an enclosing TestCase transaction here.
    def setUp(self):
        self.factory = AdminRequestFactory()
        self.product = ProductArchiveProduct.objects.create(name="设备", kingdee_code="KD-VERSIONS", product_domain="自制设备")
        self.group = ProductArchiveFieldPermissionGroup.objects.create(
            name="结构资料查看", scopes={"employees": [{"id": "reader"}]},
            field_permissions={"name": "readonly", "developmentVersions.structure": "readonly"},
        )
        self.path = f"/api/product-archive/products/{self.product.pk}/development-versions/structure/"

    def request(self, path=None, *, user="reader", method="get"):
        request = getattr(self.factory, method)(path or self.path)
        return set_business_identity(request, user) if user != "admin" else request

    def payload(self, *, page=1):
        return {"ok": True, "data": {
            "productArchiveId": self.product.pk, "mainKind": "structure", "page": page,
            "pageSize": 100, "totalPages": 2, "total": 101,
            "branches": [{"id": 41, "name": "已改名", "mainKind": "structure", "parentBranchId": None}],
            "items": [{"id": 51, "branchId": 41, "attachments": [{"id": 61, "name": "图纸.pdf", "previewUrl": "/internal/private", "downloadUrl": "/internal/private"}]}],
        }}

    def test_list_forwards_scope_and_page_and_rewrites_attachment_urls(self):
        with patch.object(api, "_open_upstream", return_value=Upstream(self.payload(page=2))) as remote:
            response = api.version_list(self.request(self.path + "?page=2"), self.product.pk, "structure")
        self.assertEqual(response.status_code, 200, response.content)
        path = remote.call_args.args[0]
        self.assertIn(f"products/{self.product.pk}/main-branches/structure/versions", path)
        self.assertIn("page=2", path)
        attachment = json.loads(response.content)["data"]["items"][0]["attachments"][0]
        self.assertEqual(attachment["downloadUrl"], self.path + "51/attachments/61/download/")
        self.assertNotIn(b"/internal/", response.content)
        self.assertEqual(response["Cache-Control"], "private, no-store")

    def availability_payload(self):
        return {"ok": True, "data": {
            "productArchiveId": self.product.pk,
            "branches": [
                {"id": 1, "parentBranchId": None, "mainKind": "structure", "versionCount": 0},
                {"id": 2, "parentBranchId": 1, "mainKind": None, "versionCount": 0},
                {"id": 3, "parentBranchId": 2, "mainKind": None, "versionCount": 1, "status": "inactive"},
                {"id": 4, "parentBranchId": None, "mainKind": "circuit", "versionCount": 0},
                {"id": 5, "parentBranchId": None, "mainKind": "firmware", "versionCount": 2},
                {"id": 6, "parentBranchId": None, "mainKind": None, "versionCount": 9},
            ],
            "items": [{"private": "must not reach browser"}],
        }}

    def test_availability_counts_descendants_and_keeps_empty_default_branches_disabled(self):
        with patch.object(api, "_open_upstream", return_value=Upstream(self.availability_payload())) as remote:
            response = api.version_availability(self.request(user="admin"), self.product.pk)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.content)["data"], {
            "productArchiveId": self.product.pk,
            "available": {"structure": True, "circuit": False, "firmware": True, "schematic": False},
        })
        self.assertEqual(remote.call_count, 1)
        self.assertIn("pageSize=1&includeInactive=true", remote.call_args.args[0])
        self.assertNotIn(b"private", response.content)
        self.assertEqual(response["Cache-Control"], "private, no-store")

    def test_availability_only_returns_permitted_fields_and_checks_domain_before_upstream(self):
        with patch.object(api, "_open_upstream", return_value=Upstream(self.availability_payload())) as remote:
            response = api.version_availability(self.request(), self.product.pk)
            self.assertEqual(json.loads(response.content)["data"]["available"], {"structure": True})
            remote.reset_mock()
            self.assertEqual(api.version_availability(self.request(user="without-permission"), self.product.pk).status_code, 403)
            self.group.scopes["managedDomains"] = [{"id": "其他产品域"}]
            self.group.save()
            self.assertEqual(api.version_availability(self.request(), self.product.pk).status_code, 403)
            remote.assert_not_called()

    def test_availability_failure_and_malformed_counts_are_not_reported_as_empty(self):
        for change in (lambda data: data.update(productArchiveId=999999),
                       lambda data: data["branches"][0].pop("mainKind"),
                       lambda data: data["branches"][0].update(versionCount=-1)):
            payload = self.availability_payload()
            change(payload["data"])
            with patch.object(api, "_open_upstream", return_value=Upstream(payload)):
                self.assertEqual(api.version_availability(self.request(), self.product.pk).status_code, 503)
        with patch.object(api, "_open_upstream", side_effect=api.VersionReadError("暂时不可用")):
            self.assertEqual(api.version_availability(self.request(), self.product.pk).status_code, 503)
        payload = self.availability_payload()
        payload["data"]["branches"] = []
        with patch.object(api, "_open_upstream", return_value=Upstream(payload)):
            response = api.version_availability(self.request(), self.product.pk)
            self.assertEqual(json.loads(response.content)["data"]["available"], {"structure": False})

    def test_availability_route_requires_login_and_never_allows_writes_or_deleted_products(self):
        from django.urls import resolve
        path = f"/api/product-archive/products/{self.product.pk}/development-versions/availability/"
        self.assertEqual(resolve(path).func, api.version_availability)
        self.assertEqual(Client().get(path).status_code, 401)
        with patch.object(api, "_open_upstream") as remote:
            self.assertEqual(api.version_availability(self.request(method="post"), self.product.pk).status_code, 405)
            self.product.deleted_at = timezone.now()
            self.product.save()
            self.assertEqual(api.version_availability(self.request(user="admin"), self.product.pk).status_code, 404)
            remote.assert_not_called()

    def test_every_read_checks_field_permission_and_domain_before_calling_service(self):
        with patch.object(api, "_open_upstream") as remote:
            for kind in ("circuit", "firmware", "schematic"):
                for view, args in ((api.version_list, {}), (api.version_attachment, {"version_id": 51, "attachment_id": 61})):
                    response = view(self.request(), self.product.pk, kind, **args)
                    self.assertEqual(response.status_code, 403)
            self.group.scopes = {"employees": [{"id": "reader"}], "managedDomains": [{"id": "其他产品域"}]}
            self.group.save()
            self.assertEqual(api.version_list(self.request(), self.product.pk, "structure").status_code, 403)
            remote.assert_not_called()

    def test_proxy_actor_does_not_grant_access(self):
        request = self.request(user="without-permission")
        request.auth_actor_user_id = "administrator"
        request.auth_is_proxy = True
        with patch.object(api, "_open_upstream") as remote:
            self.assertEqual(api.version_list(request, self.product.pk, "structure").status_code, 403)
            remote.assert_not_called()

    def test_unauthenticated_and_deleted_products_cannot_read(self):
        self.assertEqual(Client().get(self.path).status_code, 401)
        self.product.deleted_at = timezone.now()
        self.product.save()
        with patch.object(api, "_open_upstream") as remote:
            self.assertEqual(api.version_list(self.request(user="admin"), self.product.pk, "structure").status_code, 404)
            remote.assert_not_called()

    def test_file_is_streamed_with_headers_and_rechecks_revoked_permission(self):
        headers = {"Content-Type": "application/pdf", "Content-Length": "4", "Content-Disposition": 'inline; filename="drawing.pdf"', "Content-Security-Policy": "sandbox; default-src 'none'", "X-Frame-Options": "SAMEORIGIN", "Cross-Origin-Resource-Policy": "same-origin"}
        source = Upstream(b"file", headers)
        with patch.object(api, "_open_upstream", return_value=source) as remote:
            response = api.version_attachment(self.request(), self.product.pk, "structure", version_id=51, attachment_id=61)
            self.assertEqual(b"".join(response.streaming_content), b"file")
            self.assertTrue(source.closed)
            for key, value in headers.items():
                self.assertEqual(response[key], value)
            response.close()
            self.group.field_permissions = {"name": "readonly"}
            self.group.save()
            remote.reset_mock()
            self.assertEqual(api.version_attachment(self.request(), self.product.pk, "structure", version_id=51, attachment_id=61).status_code, 403)
            remote.assert_not_called()

    def test_unconsumed_file_response_closes_connection(self):
        source = Upstream(b"file")
        with patch.object(api, "_open_upstream", return_value=source):
            response = api.version_attachment(self.request(), self.product.pk, "structure", version_id=51, attachment_id=61, download=True)
            response.close()
        self.assertTrue(source.closed)

    def test_invalid_page_and_writes_do_not_reach_upstream(self):
        with patch.object(api, "_open_upstream") as remote:
            for query in ("?page=", "?page=0", "?page=1&page=2", "?page=x"):
                self.assertEqual(api.version_list(self.request(self.path + query), self.product.pk, "structure").status_code, 400)
            self.assertEqual(api.version_list(self.request(method="post"), self.product.pk, "structure").status_code, 405)
            remote.assert_not_called()

    def test_upstream_failure_and_mismatched_scope_do_not_look_like_empty_data(self):
        payload = self.payload()
        payload["data"]["mainKind"] = "circuit"
        for source in (Upstream(payload), Upstream(b"not-json")):
            with patch.object(api, "_open_upstream", return_value=source):
                self.assertEqual(api.version_list(self.request(), self.product.pk, "structure").status_code, 503)

    def test_malformed_attachment_and_unknown_branch_are_unavailable(self):
        for field, value in (("id", "invalid"), ("branchId", 999)):
            payload = self.payload()
            payload["data"]["items"][0][field] = value
            with patch.object(api, "_open_upstream", return_value=Upstream(payload)):
                self.assertEqual(api.version_list(self.request(), self.product.pk, "structure").status_code, 503)

    def test_disabling_field_for_domain_overrides_an_admin_read(self):
        ProductArchiveDomainFieldConfig.objects.update_or_create(key="default", defaults={"items": {"自制设备": ["name"]}})
        with patch.object(api, "_open_upstream") as remote:
            self.assertEqual(api.version_list(self.request(user="admin"), self.product.pk, "structure").status_code, 403)
            remote.assert_not_called()

    @patch.dict("os.environ", {"AUTH_SERVICE_INTROSPECTION_SECRET_FILE": "", "AUTH_SERVICE_INTROSPECTION_SECRET": "test-secret"})
    def test_credentials_are_backend_only_and_upstream_errors_are_sanitized(self):
        for exc, status in ((URLError("private-storage-or-secret"), 503), (HTTPError("http://internal", 403, "secret", {}, None), 503), (HTTPError("http://internal", 404, "missing", {}, None), 404)):
            with patch("urllib.request.OpenerDirector.open", side_effect=exc) as remote:
                response = api.version_attachment(self.request(), self.product.pk, "structure", version_id=51, attachment_id=61)
                self.assertEqual(response.status_code, status)
                self.assertNotIn(b"test-secret", response.content)
                self.assertNotIn(b"private-storage", response.content)
                request = remote.call_args.args[0]
                self.assertEqual(request.get_header("X-internal-service"), "product-archive-backend")
                self.assertEqual(request.get_header("X-internal-auth-secret"), "test-secret")
                self.assertFalse(request.has_header("Authorization"))

    def test_fields_are_readonly_and_not_persisted_or_exported(self):
        permissions = views.effective_product_field_permissions(self.request(user="admin"), "自制设备")
        for key in DEVELOPMENT_VERSION_FIELD_KEYS:
            self.assertEqual(permissions[key], "readonly")
            self.assertEqual(views.normalize_product_field_permission("edit", key), "readonly")
        normalized = views.normalize_product_resource_urls({"name": "unchanged", "developmentVersions": {"structure": {"forged": True}}})
        self.assertNotIn("developmentVersions", normalized)
        exported = {field["key"] for field in views.product_export_field_definitions()}
        self.assertFalse(exported.intersection(DEVELOPMENT_VERSION_FIELD_KEYS))

    def test_migration_preserves_existing_permissions_and_enables_domain_fields(self):
        config, _ = ProductArchiveDomainFieldConfig.objects.update_or_create(key="default", defaults={"items": {"自制设备": ["name"]}})
        admin, _ = ProductArchiveFieldPermissionGroup.objects.update_or_create(name="系统管理员", defaults={"field_permissions": {"name": "edit"}})
        revision, _ = ProductArchiveConfigurationRevision.objects.update_or_create(key="product-field-permissions", defaults={"revision": 5})
        migration = importlib.import_module("product_archive.migrations.0071_development_version_fields")
        migration.add_version_fields(apps, None)
        config.refresh_from_db(); admin.refresh_from_db(); self.group.refresh_from_db(); revision.refresh_from_db()
        self.assertTrue(DEVELOPMENT_VERSION_FIELD_KEYS.issubset(set(config.items["自制设备"])))
        self.assertEqual(admin.field_permissions["name"], "edit")
        self.assertEqual(self.group.field_permissions["name"], "readonly")
        self.assertEqual(revision.revision, 6)
        for key in DEVELOPMENT_VERSION_FIELD_KEYS:
            self.assertEqual(admin.field_permissions[key], "readonly")
        self.assertEqual(self.group.field_permissions["developmentVersions.firmware"], "hidden")
