import importlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from . import test_http_contracts as contracts, views
from .file_access import product_archive_file_root
from .file_cleanup import cleanup_orphaned_archive_files
from .models import ProductArchiveHistory, ProductArchiveProduct


class ProductMaterialFileTests(TestCase):
    def setUp(self):
        contracts.ProductArchiveHttpContractTests.setUp(self)
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.settings_override = override_settings(BASE_DIR=Path(self.temp.name))
        self.settings_override.enable()
        self.addCleanup(self.settings_override.disable)
        self.product = views.upsert_product({"name": "资料设备", "kingdeeCode": "MATERIAL-1", "productDomain": "Domain A"})
        self.other = views.upsert_product({"name": "其他设备", "kingdeeCode": "MATERIAL-2", "productDomain": "Domain A"})

    def upload(self, key="testFiles", name="测试报告.pdf", product=None, content=b"%PDF-test", **extra):
        return self.client.post("/api/product-archive/files/upload/", {
            "kind": key, "productId": (product or self.product).pk,
            "file": SimpleUploadedFile(name, content, content_type="application/octet-stream"), **extra,
        })

    def save(self, **fields):
        detail = self.client.get(f"/api/product-archive/products/{self.product.pk}/").json()["item"]
        return self.client.put(f"/api/product-archive/products/{self.product.pk}/", data=json.dumps({**detail, **fields}), content_type="application/json")

    def test_multiple_files_persist_in_order_and_keep_fields_independent(self):
        first = self.upload().json()["item"]
        second = self.upload(name="测试数据.xlsx", content=b"spreadsheet").json()["item"]
        dev = self.upload("developmentFiles", "设计源文件.zip", content=b"zip source").json()["item"]
        response = self.save(testFiles=[first, second], developmentFiles=[dev])
        self.assertEqual(response.status_code, 200, response.content)
        item = response.json()["item"]
        self.assertEqual([entry["fileName"] for entry in item["testFiles"]], ["测试报告.pdf", "测试数据.xlsx"])
        self.assertEqual(item["developmentFiles"][0]["fileName"], "设计源文件.zip")
        self.assertEqual(ProductArchiveHistory.objects.filter(target_type="product").count(), 1)
        summary = views.product_list_to_dict(ProductArchiveProduct.objects.get(pk=self.product.pk))
        self.assertEqual(len(summary["testFilesSummary"]), 2)
        self.assertNotIn("url", summary["testFilesSummary"][0])
        download = self.client.get(item["testFiles"][0]["url"])
        self.assertEqual(download.status_code, 200)
        self.assertIn("attachment;", download["Content-Disposition"])
        self.assertEqual(download["X-Content-Type-Options"], "nosniff")
        self.assertEqual(b"".join(download.streaming_content), b"%PDF-test")
        self.assertEqual(self.client.get(item["testFiles"][0]["url"].split("?")[0]).status_code, 403)

    def test_hidden_readonly_and_domain_scope_apply_to_all_file_operations(self):
        for key in views.PRODUCT_MATERIAL_FIELDS:
            with self.subTest(key=key):
                file = self.upload(key).json()["item"]
                saved = self.save(**{key: [file]}).json()["item"]
                url = saved[key][0]["url"]
                for permission in ["hidden", "readonly"]:
                    with patch.object(views, "request_is_product_archive_admin", return_value=False), patch.object(
                        views, "effective_product_field_permissions", return_value={key: permission, "imageData": "edit"}
                    ), patch.object(views, "product_in_managed_domain_scope", return_value=True), patch.object(views, "payload_in_managed_domain_scope", return_value=True), patch.object(views, "effective_product_managed_domain_names", return_value=["Domain A"]):
                        detail = self.client.get(f"/api/product-archive/products/{self.product.pk}/").json()["item"]
                        self.assertEqual(key in detail, permission == "readonly")
                        listing = self.client.get("/api/product-archive/products/").json()["items"]
                        row = next(item for item in listing if item["id"] == self.product.pk)
                        self.assertEqual(f"{key}Summary" in row, permission == "readonly")
                        response = self.client.get(url)
                        self.assertEqual(response.status_code, 200 if permission == "readonly" else 403)
                        if response.streaming:
                            b"".join(response.streaming_content)
                        self.assertEqual(self.upload(key).status_code, 403)
                        self.assertEqual(self.client.post("/api/product-archive/files/discard/", data=json.dumps({"kind": key, "productId": self.product.pk, "url": url}), content_type="application/json").status_code, 403)
                        preserved = self.save(**{key: []})
                        self.assertEqual(preserved.status_code, 200, preserved.content)
                        self.product.refresh_from_db()
                        self.assertEqual(len(self.product.payload[key]), 1)
                with patch.object(views, "product_in_managed_domain_scope", return_value=False):
                    self.assertEqual(self.client.get(url).status_code, 403)
                    self.assertEqual(self.upload(key).status_code, 403)

    def test_noneditable_fields_on_legacy_products_cannot_receive_first_attachment(self):
        # Legacy payloads have no attachment keys. A submitted first value must
        # still be ignored when a user's field access has become readonly/hidden.
        self.assertNotIn("testFiles", self.product.payload)
        file = self.upload().json()["item"]
        for permission in ("readonly", "hidden"):
            with patch.object(views, "effective_product_field_permissions", return_value={"testFiles": permission, "name": "edit"}):
                response = self.save(testFiles=[file])
                self.assertEqual(response.status_code, 200, response.content)
                self.product.refresh_from_db()
                self.assertEqual(self.product.payload.get("testFiles"), [])

    def test_product_and_field_ownership_are_validated_on_save_and_discard(self):
        file = self.upload().json()["item"]
        self.assertEqual(self.save(developmentFiles=[file]).status_code, 400)
        foreign = self.upload(product=self.other).json()["item"]
        self.assertEqual(self.save(testFiles=[foreign]).status_code, 400)
        for value in [[{"url": "https://example.org/report.pdf"}], ["invalid"], {}]:
            self.assertEqual(self.save(testFiles=value).status_code, 400)
        self.assertEqual(self.save(testFiles=[{**file, "url": file["url"].replace("/testFiles/", "/testFiles/../developmentFiles/")}]).status_code, 400)
        discard = self.client.post("/api/product-archive/files/discard/", data=json.dumps({"kind": "testFiles", "productId": self.other.pk, "url": file["url"]}), content_type="application/json")
        self.assertEqual(discard.status_code, 400)
        self.assertEqual(self.upload(productId="not-a-product").status_code, 400)

    def test_limits_deduplication_and_replacement_cleanup(self):
        file = self.upload().json()["item"]
        self.assertEqual(self.save(testFiles=[file] * 21).status_code, 400)
        response = self.save(testFiles=[file, file])
        self.assertEqual(len(response.json()["item"]["testFiles"]), 1)
        disk = product_archive_file_root() / file["relativePath"]
        self.assertTrue(disk.exists())
        discard = self.client.post("/api/product-archive/files/discard/", data=json.dumps({"kind": "testFiles", "productId": self.product.pk, "url": file["url"]}), content_type="application/json")
        self.assertEqual(discard.status_code, 409)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.save(testFiles=[]).status_code, 200)
            self.assertTrue(disk.exists())
        self.assertFalse(disk.exists())
        with patch.object(views, "PRODUCT_ARCHIVE_FILE_MAX_SIZE", 8):
            self.assertEqual(self.upload(content=b"ninebytes").status_code, 413)

    def test_unsaved_files_are_edit_only_and_orphans_can_be_removed(self):
        file = self.upload().json()["item"]
        with patch.object(views, "effective_product_field_permissions", return_value={"testFiles": "readonly"}):
            self.assertEqual(self.client.get(file["url"]).status_code, 403)
        removed = cleanup_orphaned_archive_files(older_than_seconds=0)
        self.assertIn(file["relativePath"], removed)
        self.assertEqual(self.save(testFiles=[file]).status_code, 400)
        file = self.upload().json()["item"]
        response = self.client.post("/api/product-archive/files/discard/", data=json.dumps({"kind": "testFiles", "productId": self.product.pk, "url": file["url"]}), content_type="application/json")
        self.assertEqual(response.status_code, 200)
        self.assertFalse((product_archive_file_root() / file["relativePath"]).exists())

    def test_permission_migration_preserves_existing_choices(self):
        from django.apps import apps
        from .models import ProductArchiveDomainFieldConfig, ProductArchiveFieldPermissionGroup
        config, _ = ProductArchiveDomainFieldConfig.objects.update_or_create(key="default", defaults={"items": {"Domain A": ["name"]}})
        group = ProductArchiveFieldPermissionGroup.objects.create(name="资料查看", field_permissions={"name": "edit", "testFiles": "readonly"})
        migration = importlib.import_module("product_archive.migrations.0089_product_material_files")
        migration.add_material_fields(apps, None)
        group.refresh_from_db()
        config.refresh_from_db()
        self.assertEqual(group.field_permissions["testFiles"], "readonly")
        self.assertEqual(group.field_permissions["developmentFiles"], "hidden")
        self.assertEqual(group.field_permissions["name"], "edit")
        self.assertIn("developmentFiles", config.items["Domain A"])
