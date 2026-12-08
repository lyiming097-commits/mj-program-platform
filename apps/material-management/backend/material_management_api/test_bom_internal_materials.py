# Consumer contracts migrated from product-archive; only module paths and migration readiness differ.
import json
from io import BytesIO
from datetime import timedelta
from unittest.mock import patch
from urllib.error import HTTPError

from django.test import RequestFactory, TestCase
from django.utils import timezone

from .bom.service_auth import InternalServiceAuthError
from .bom.internal_materials import product_catalog_materials
from .bom.models import ProductArchiveBaseBomMaterial as Material, BomMigrationState


class MigratedInternalMaterialTests(TestCase):
    def setUp(self):
        BomMigrationState.objects.create(pk=1,digest='a'*64,manifest={})

    def request(self, **params):
        return RequestFactory().get("/api/internal/material-catalog/materials/", params)

    def create(self, code, **kwargs):
        return Material.objects.create(material_code=code, material_name=code, unit="件", supply_type="外购", **kwargs)

    @patch("material_management_api.bom.internal.validate_internal_service_request", return_value={})
    def test_stable_pages_include_disabled_and_deleted_tombstones(self, auth):
        a = self.create("A")
        b = self.create("B", material_status="废弃")
        c = self.create("C", deleted_at=timezone.now())
        same_time = timezone.now() - timedelta(minutes=1)
        Material.objects.update(updated_at=same_time)
        first = product_catalog_materials(self.request(limit=2))
        data = json.loads(first.content)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first["Cache-Control"], "private, no-store")
        self.assertEqual([row["id"] for row in data["items"]], [a.pk, b.pk])
        self.assertEqual([row["deleted"] for row in data["items"]], [False, True])
        self.create("AFTER-WINDOW")
        second = json.loads(product_catalog_materials(self.request(limit=2, cursor=data["nextCursor"], syncUntil=data["syncUntil"])).content)
        self.assertEqual([row["id"] for row in second["items"]], [c.pk])
        self.assertTrue(second["items"][0]["deleted"])
        self.assertIsNone(second["nextCursor"])
        self.assertEqual(auth.call_args.kwargs["allowed_services"], ("procurement-management-backend", "warehouse-management-backend", "production-scheduling-backend"))
        self.assertEqual(set(second["items"][0]), {"id", "updatedAt", "materialCode", "materialName", "materialSpec", "unit", "materialCategory", "supplyType", "deleted"})

    @patch("material_management_api.bom.internal.validate_internal_service_request", return_value={})
    def test_id_and_incremental_filters_and_signed_scope(self, _auth):
        a, b = self.create("A"), self.create("B")
        old = timezone.now() - timedelta(days=1)
        Material.objects.filter(pk=a.pk).update(updated_at=old)
        recent = (timezone.now() - timedelta(hours=1)).isoformat()
        data = json.loads(product_catalog_materials(self.request(updatedSince=recent)).content)
        self.assertEqual([row["id"] for row in data["items"]], [b.pk])
        data = json.loads(product_catalog_materials(self.request(materialIds=str(a.pk))).content)
        self.assertEqual([row["id"] for row in data["items"]], [a.pk])
        data = json.loads(product_catalog_materials(self.request(limit=1)).content)
        for params in [{"cursor": data["nextCursor"] + "x"}, {"cursor": data["nextCursor"], "materialIds": str(a.pk)},
                       {"cursor": data["nextCursor"], "syncUntil": old.isoformat()}]:
            self.assertEqual(product_catalog_materials(self.request(**params)).status_code, 400)

    @patch("material_management_api.bom.internal.validate_internal_service_request", return_value={})
    def test_invalid_query_and_methods(self, _auth):
        for params in [{"limit": "0"}, {"limit": "501"}, {"materialIds": "-1"}, {"materialIds": "1,"},
                       {"updatedSince": "2026-01-01"}, {"syncUntil": (timezone.now()+timedelta(days=1)).isoformat()},
                       {"arbitrary": "value"}, {"limit": [1, 2]}]:
            self.assertEqual(product_catalog_materials(self.request(**params)).status_code, 400, params)
        self.assertEqual(product_catalog_materials(RequestFactory().post("/api/internal/material-catalog/materials/")).status_code, 405)

    @patch("material_management_api.bom.internal.validate_internal_service_request")
    def test_service_denial_returns_no_materials(self, auth):
        auth.side_effect = InternalServiceAuthError("Denied", status_code=403, code="FORBIDDEN")
        response = product_catalog_materials(self.request())
        self.assertEqual(response.status_code, 403)
        self.assertNotIn("items", json.loads(response.content))

    @patch("material_management_api.bom.internal.validate_internal_service_request", return_value={"serviceName":"warehouse-management-backend"})
    def test_warehouse_gets_only_material_subjects_and_no_prices(self, auth):
        self.create("0001", subject_level_one="原料", subject_level_two="金属", subject_level_three="板材")
        row = json.loads(product_catalog_materials(self.request()).content)["items"][0]
        self.assertEqual([row[key] for key in ("subjectLevelOne", "subjectLevelTwo", "subjectLevelThree")], ["原料", "金属", "板材"])
        self.assertEqual(set(row), {"id", "updatedAt", "materialCode", "materialName", "materialSpec", "unit", "materialCategory", "supplyType", "deleted", "subjectLevelOne", "subjectLevelTwo", "subjectLevelThree"})

    @patch("material_management_api.bom.internal.validate_internal_service_request", return_value={"serviceName":"warehouse-management-backend"})
    def test_warehouse_full_paging_rejects_source_mutation(self, auth):
        self.create("A");self.create("B")
        first=json.loads(product_catalog_materials(self.request(limit=1)).content)
        self.create("C")
        response=product_catalog_materials(self.request(limit=1,cursor=first["nextCursor"],syncUntil=first["syncUntil"]))
        self.assertEqual(response.status_code,409)
        self.assertEqual(json.loads(response.content)["code"],"MATERIAL_CATALOG_CHANGED")

    @patch("material_management_api.bom.internal.validate_internal_service_request", return_value={"serviceName":"production-scheduling-backend"})
    def test_production_has_versioned_read_only_feed_without_prices_or_hours(self, auth):
        Material.objects.create(material_code="MAKE",material_name="自制件",unit="",supply_type="自制",piece_work_hours="1.123456")
        self.create("BUY")
        first=json.loads(product_catalog_materials(self.request(limit=1)).content)
        self.assertEqual(first['catalogCount'],2)
        self.assertEqual(len(first['catalogVersion']),64)
        self.assertEqual(first['items'][0]['unit'],'')
        self.assertNotIn('pieceWorkHours',first['items'][0])
        self.assertNotIn('subjectLevelOne',first['items'][0])
        self.create("AFTER")
        response=product_catalog_materials(self.request(limit=1,cursor=first['nextCursor'],syncUntil=first['syncUntil']))
        self.assertEqual(response.status_code,409)

    @patch("material_management_api.bom.service_auth.urllib.request.urlopen")
    def test_production_service_is_verified_on_every_page_and_has_materials_only_access(self, auth):
        self.create("FIRST")
        self.create("SECOND")
        auth.return_value.__enter__.return_value.read.return_value = json.dumps({
            "ok": True, "serviceName": "production-scheduling-backend",
        }).encode()
        headers = {"HTTP_X_INTERNAL_SERVICE": "production-scheduling-backend",
                   "HTTP_X_INTERNAL_AUTH_SECRET": "isolated-material-test-only"}
        factory = RequestFactory()
        first_request = factory.get("/api/internal/material-catalog/materials/", {"limit": 1}, **headers)
        first = product_catalog_materials(first_request)
        self.assertEqual(first.status_code, 200)
        payload = json.loads(first.content)
        second = product_catalog_materials(factory.get("/api/internal/material-catalog/materials/", {
            "limit": 1, "cursor": payload["nextCursor"], "syncUntil": payload["syncUntil"],
        }, **headers))
        self.assertEqual(second.status_code, 200)
        self.assertEqual(auth.call_count, 2)
        self.assertEqual(json.loads(second.content)["catalogVersion"], payload["catalogVersion"])
        self.assertEqual(payload["catalogCount"], 2)
        self.assertEqual(Material.objects.count(), 2)
        from .bom.internal import _require_catalog_access
        with self.settings(PRODUCT_ARCHIVE_CATALOG_ALLOWED_SERVICES=("cable-mall-backend",)):
            _, denied = _require_catalog_access(first_request, allowed_services=('product-archive-backend',))
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(json.loads(denied.content)["code"], "INTERNAL_SERVICE_FORBIDDEN")

    @patch("material_management_api.bom.service_auth.urllib.request.urlopen")
    def test_missing_service_credentials_are_rejected_before_auth_or_material_read(self, auth):
        self.create("PRIVATE")
        with self.assertNumQueries(0):
            response = product_catalog_materials(self.request())
        self.assertEqual(response.status_code, 403)
        self.assertEqual(json.loads(response.content)["code"], "MISSING_INTERNAL_CREDENTIALS")
        self.assertNotIn("items", json.loads(response.content))
        auth.assert_not_called()

    @patch("material_management_api.bom.service_auth.urllib.request.urlopen")
    def test_rejected_production_credentials_return_no_materials(self, auth):
        auth.side_effect = HTTPError("http://isolated-auth/validate", 403, "Forbidden", {}, BytesIO(
            json.dumps({"ok": False, "code": "INTERNAL_SERVICE_REJECTED", "error": "Denied"}).encode()))
        request = RequestFactory().get("/api/internal/material-catalog/materials/",
            HTTP_X_INTERNAL_SERVICE="production-scheduling-backend",
            HTTP_X_INTERNAL_AUTH_SECRET="invalid-test-only")
        with self.assertNumQueries(0):
            response = product_catalog_materials(request)
        self.assertEqual(response.status_code, 403)
        self.assertNotIn("items", json.loads(response.content))

    @patch("material_management_api.bom.service_auth.urllib.request.urlopen")
    def test_other_valid_service_cannot_read_materials(self, auth):
        auth.return_value.__enter__.return_value.read.return_value = json.dumps({
            "ok": True, "serviceName": "cable-mall-backend",
        }).encode()
        request = RequestFactory().get("/api/internal/material-catalog/materials/",
            HTTP_X_INTERNAL_SERVICE="cable-mall-backend",
            HTTP_X_INTERNAL_AUTH_SECRET="isolated-material-test-only")
        with self.assertNumQueries(0):
            response = product_catalog_materials(request)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(json.loads(response.content)["code"], "INTERNAL_SERVICE_FORBIDDEN")

    @patch("material_management_api.bom.service_auth.urllib.request.urlopen")
    def test_verified_identity_must_match_production_service_header(self, auth):
        auth.return_value.__enter__.return_value.read.return_value = json.dumps({
            "ok": True, "serviceName": "warehouse-management-backend",
        }).encode()
        request = RequestFactory().get("/api/internal/material-catalog/materials/",
            HTTP_X_INTERNAL_SERVICE="production-scheduling-backend",
            HTTP_X_INTERNAL_AUTH_SECRET="isolated-material-test-only")
        with self.assertNumQueries(0):
            response = product_catalog_materials(request)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(json.loads(response.content)["code"], "INTERNAL_SERVICE_MISMATCH")
