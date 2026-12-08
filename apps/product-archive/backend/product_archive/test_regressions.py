import io
import json
import os
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext, override_settings
from django.utils import timezone
from PIL import Image

from . import views
from .file_access import signed_file_url
from .image_cache import product_image_variant_path
from .management.commands.repair_product_category_bindings import map_source_category_paths
from .models import (
    ProductArchiveCategoryTree,
    ProductArchiveCertificate,
    ProductArchiveCommodity,
    ProductArchiveCommodityField,
    ProductArchiveCommodityOption,
    ProductArchiveCommodityProduct,
    ProductArchiveDomainFieldConfig,
    ProductArchiveFieldDefinition,
    ProductArchiveFieldPermissionGroup,
    ProductArchiveHistory,
    ProductArchiveParameter,
    ProductArchiveProduct,
    ProductArchiveProductCommodityValue,
    ProductArchiveProductOptionalGroup,
    ProductArchiveProductOptionalItem,
    ProductArchiveProductParameter,
    ProductArchiveSensitiveWord,
)
from .test_support import (
    AdminRequestFactory,
    TestEmployee as Employee,
    add_current_revisions,
    close_response_resources,
    set_business_identity,
)


class ProductArchiveRegressionTests(TestCase):
    def setUp(self):
        self.factory = AdminRequestFactory()

    def product_pk(self, kingdee_code):
        return ProductArchiveProduct.objects.get(kingdee_code=kingdee_code).pk

    def json_request(self, method, path, payload=None, user_id=""):
        request_method = getattr(self.factory, method.lower())
        body = json.dumps(add_current_revisions(path, payload), ensure_ascii=False).encode("utf-8")
        request = request_method(path, data=body, content_type="application/json")
        if user_id:
            set_business_identity(request, user_id)
        return request

    def get_request(self, path, user_id=""):
        request = self.factory.get(path)
        if user_id:
            set_business_identity(request, user_id)
        return request

    def delete_request(self, path, user_id=""):
        request = self.factory.delete(path)
        if user_id:
            set_business_identity(request, user_id)
        return request

    def response_json(self, response):
        return json.loads(response.content.decode("utf-8"))

    def assert_client_error(self, response):
        self.assertGreaterEqual(response.status_code, 400)
        self.assertLess(response.status_code, 500)

    def set_domains(self, *names):
        items = [
            {"id": f"DOMAIN-{index}", "name": name, "children": []}
            for index, name in enumerate(names, start=1)
        ]
        ProductArchiveCategoryTree.objects.update_or_create(
            key="default",
            defaults={"items": items},
        )
        return items

    def test_managed_domain_scope_repairs_regenerated_id_by_unique_name(self):
        repaired = views.canonicalize_managed_domain_scope_items(
            [
                {"id": "OLD-DOMAIN", "name": "自制设备"},
                {"id": "REMOVED-DOMAIN", "name": "已删除域"},
            ],
            {"NEW-DOMAIN": "自制设备"},
        )

        self.assertEqual(
            repaired,
            [
                {"id": "NEW-DOMAIN", "name": "自制设备"},
                {"id": "REMOVED-DOMAIN", "name": "已删除域"},
            ],
        )

    def create_admin(self, user_id="U-ADMIN", name="Archive Admin"):
        employee = Employee.objects.create(user_id=user_id, name=name)
        ProductArchiveFieldPermissionGroup.objects.create(
            name=views.PRODUCT_ARCHIVE_SYSTEM_ADMIN_GROUP_NAME,
            scopes={"employees": [{"id": user_id, "name": name}]},
            field_permissions={},
        )
        return employee

    def create_domain_editor(self, allowed_domain, denied_domain, user_id="U-DOMAIN"):
        employee = Employee.objects.create(user_id=user_id, name="Domain Editor")
        editable = {key: "edit" for key in views.product_field_keys()}
        hidden = {key: "hidden" for key in views.product_field_keys()}
        ProductArchiveFieldPermissionGroup.objects.create(
            name="Domain scoped editor",
            scopes={
                "employees": [{"id": user_id, "name": employee.name}],
                "managedDomains": [{"id": "DOMAIN-1", "name": allowed_domain}],
            },
            field_permissions={},
            payload={
                "domainFieldPermissions": {
                    allowed_domain: editable,
                    denied_domain: hidden,
                }
            },
        )
        return employee

    def test_missing_domain_field_config_enables_new_domain_without_overriding_explicit_empty_config(self):
        normalized = views.normalize_domain_field_config_items(
            {"Existing": []},
            ["Existing", "New"],
            ["name", "model"],
        )

        self.assertEqual(normalized["Existing"], [])
        self.assertEqual(normalized["New"], ["name", "model"])

    def test_automatic_price_fields_use_reference_price_labels(self):
        labels_by_key = {
            field["key"]: field["label"]
            for field in views.SYSTEM_PRODUCT_FIELD_DEFINITIONS
        }

        self.assertEqual(
            {
                key: labels_by_key[key]
                for key in (
                    "priceInfo.a0Auto",
                    "priceInfo.a1Auto",
                    "priceInfo.salespersonAuto",
                    "priceInfo.dealerAuto",
                    "priceInfo.budgetAuto",
                    "priceInfo.marketAuto",
                )
            },
            {
                "priceInfo.a0Auto": "A0参考价",
                "priceInfo.a1Auto": "A1参考价",
                "priceInfo.salespersonAuto": "业务员参考价",
                "priceInfo.dealerAuto": "经销商参考价",
                "priceInfo.budgetAuto": "预算参考价",
                "priceInfo.marketAuto": "市场参考价",
            },
        )

    def test_product_package_measurements_recompute_volume_and_keep_stable_shape(self):
        product = views.upsert_product({
            "kingdeeCode": "P-PACKAGE-MEASUREMENTS",
            "name": "包装尺寸测试产品",
            "productDomain": "Domain A",
            "packageSize": {
                "length": "100",
                "width": "80.5",
                "height": "50",
                "volumeM3": "999",
            },
            "productSize": {
                "length": "90",
                "width": "70",
                "height": "40",
                "volumeM3": "999",
            },
            "grossWeight": "12.345678",
            "netWeight": "10.25",
        })

        self.assertEqual(
            product.payload["packageSize"],
            {"length": "100", "width": "80.5", "height": "50", "volumeM3": "0.41"},
        )
        self.assertEqual(
            product.payload["productSize"],
            {"length": "90", "width": "70", "height": "40", "volumeM3": "0.26"},
        )
        self.assertEqual(product.payload["grossWeight"], "12.345678")
        self.assertEqual(product.payload["netWeight"], "10.25")
        self.assertEqual(
            views.product_to_dict(product)["packageSize"],
            product.payload["packageSize"],
        )
        self.assertEqual(
            {
                field["key"]
                for field in views.SYSTEM_PRODUCT_FIELD_DEFINITIONS
                if field["key"] in {"packageSize", "productSize", "grossWeight", "netWeight"}
            },
            {"packageSize", "productSize", "grossWeight", "netWeight"},
        )

        rounded_up = views.normalize_product_package_size({
            "length": "100",
            "width": "100",
            "height": "141.2",
        })
        self.assertEqual(rounded_up["volumeM3"], "1.42")

    def test_product_package_measurements_reject_invalid_values(self):
        with self.assertRaisesMessage(ValueError, "包装长度不能小于0"):
            views.normalize_product_package_size({"length": "-1", "width": "2", "height": "3"})
        with self.assertRaisesMessage(ValueError, "产品毛重必须是有效数字"):
            views.normalize_product_gross_weight("not-a-number")
        with self.assertRaisesMessage(ValueError, "产品长度不能小于0"):
            views.normalize_product_size({"length": "-1", "width": "2", "height": "3"})
        with self.assertRaisesMessage(ValueError, "产品净重必须是有效数字"):
            views.normalize_product_net_weight("not-a-number")

    def test_product_other_information_is_normalized_and_has_a_stable_shape(self):
        product = views.upsert_product({
            "kingdeeCode": "P-OTHER-INFORMATION",
            "name": "其他信息测试产品",
            "productDomain": "Domain A",
            "hasDebuggingFee": "是",
            "debuggingFee": "12.30",
            "hasInstallationFee": False,
            "installationFee": "99.99",
        })

        self.assertTrue(product.payload["hasDebuggingFee"])
        self.assertEqual(product.payload["debuggingFee"], "12.3")
        self.assertFalse(product.payload["hasInstallationFee"])
        self.assertEqual(product.payload["installationFee"], "")

        legacy = ProductArchiveProduct.objects.create(
            kingdee_code="P-OTHER-LEGACY",
            name="旧产品",
            payload={},
        )
        legacy_payload = views.product_to_dict(legacy)
        self.assertFalse(legacy_payload["hasDebuggingFee"])
        self.assertEqual(legacy_payload["debuggingFee"], "")
        self.assertFalse(legacy_payload["hasInstallationFee"])
        self.assertEqual(legacy_payload["installationFee"], "")
        self.assertEqual(
            {
                field["key"]
                for field in views.SYSTEM_PRODUCT_FIELD_DEFINITIONS
                if field["group"] == "其他信息"
            },
            {
                "hasDebuggingFee",
                "debuggingFee",
                "hasInstallationFee",
                "installationFee",
            },
        )

    def test_product_other_information_rejects_invalid_amounts_and_flags(self):
        for value, message in (
            ("-0.01", "调试费不能小于0"),
            ("NaN", "调试费必须是有效数字"),
            ("Infinity", "调试费必须是有效数字"),
            ("1.234", "调试费最多保留2位小数"),
        ):
            with self.subTest(value=value):
                with self.assertRaisesMessage(ValueError, message):
                    views.upsert_product({
                        "kingdeeCode": f"P-OTHER-INVALID-{value}",
                        "name": "非法费用产品",
                        "hasDebuggingFee": True,
                        "debuggingFee": value,
                    })
        with self.assertRaisesMessage(ValueError, "是否有调试费必须选择是或否"):
            views.upsert_product({
                "kingdeeCode": "P-OTHER-INVALID-FLAG",
                "name": "非法单选产品",
                "hasDebuggingFee": "待确认",
            })

    def test_product_other_information_respects_individual_field_permissions(self):
        product = views.upsert_product({
            "kingdeeCode": "P-OTHER-PERMISSIONS",
            "name": "费用权限产品",
            "hasDebuggingFee": True,
            "debuggingFee": "25.50",
            "hasInstallationFee": True,
            "installationFee": "80",
        })

        payload = views.product_to_dict(product, field_permissions={
            "hasDebuggingFee": "hidden",
            "debuggingFee": "readonly",
            "hasInstallationFee": "readonly",
            "installationFee": "hidden",
        })

        self.assertNotIn("hasDebuggingFee", payload)
        self.assertEqual(payload["debuggingFee"], "25.5")
        self.assertTrue(payload["hasInstallationFee"])
        self.assertNotIn("installationFee", payload)

    def test_category_save_synchronizes_new_domain_field_and_group_permissions(self):
        admin = self.create_admin()
        previous_items = self.set_domains("Domain A")
        ProductArchiveDomainFieldConfig.objects.update_or_create(
            key="default",
            defaults={"items": {"Domain A": ["name"], "Stale Domain": ["model"]}},
        )
        regular_group = ProductArchiveFieldPermissionGroup.objects.create(
            name="Regular group",
            scopes={"employees": [{"id": "U-REGULAR", "name": "Regular"}]},
            field_permissions={},
            payload={
                "domainFieldPermissions": {
                    "Domain A": {"name": "readonly"},
                    "Stale Domain": {"name": "edit"},
                },
            },
        )
        next_items = [
            *previous_items,
            {"id": "DOMAIN-2", "name": "Domain B", "children": []},
        ]

        response = views.categories(self.json_request(
            "put",
            "/api/product-archive/categories/",
            {"items": next_items},
            admin.user_id,
        ))

        self.assertEqual(response.status_code, 200)
        field_config = ProductArchiveDomainFieldConfig.objects.get(key="default").items
        self.assertEqual(set(field_config), {"Domain A", "Domain B"})
        self.assertEqual(field_config["Domain A"], ["name"])
        self.assertEqual(
            field_config["Domain B"],
            views.product_domain_field_config_keys(),
        )

        system_group = ProductArchiveFieldPermissionGroup.objects.get(
            name=views.PRODUCT_ARCHIVE_SYSTEM_ADMIN_GROUP_NAME,
        )
        system_permissions = system_group.payload["domainFieldPermissions"]
        self.assertEqual(set(system_permissions), {"Domain A", "Domain B"})
        self.assertEqual(system_permissions["Domain B"]["name"], "edit")
        self.assertEqual(system_permissions["Domain B"]["priceInfo.a0Auto"], "readonly")

        regular_group.refresh_from_db()
        regular_permissions = regular_group.payload["domainFieldPermissions"]
        self.assertEqual(set(regular_permissions), {"Domain A", "Domain B"})
        self.assertEqual(regular_permissions["Domain A"]["name"], "readonly")
        self.assertEqual(regular_permissions["Domain B"]["name"], "hidden")

    def test_category_rename_updates_managed_domain_scope_name(self):
        admin = self.create_admin()
        self.set_domains("Domain A")
        regular_group = ProductArchiveFieldPermissionGroup.objects.create(
            name="Renamed domain group",
            scopes={"managedDomains": [{"id": "DOMAIN-1", "name": "Domain A"}]},
            field_permissions={},
        )

        response = views.categories(self.json_request(
            "put",
            "/api/product-archive/categories/",
            {"items": [{"id": "DOMAIN-1", "name": "Domain A renamed", "children": []}]},
            admin.user_id,
        ))

        self.assertEqual(response.status_code, 200)
        regular_group.refresh_from_db()
        self.assertEqual(
            regular_group.scopes["managedDomains"],
            [{"id": "DOMAIN-1", "name": "Domain A renamed"}],
        )

    def test_permission_save_canonicalizes_domain_name_by_stable_id(self):
        self.set_domains("Current domain")
        system_group = {
            "name": views.PRODUCT_ARCHIVE_SYSTEM_ADMIN_GROUP_NAME,
            "scopes": {},
            "fieldPermissions": {},
        }
        response = views.product_field_permissions(self.json_request(
            "put",
            "/api/product-archive/product-field-permissions/",
            {
                "fields": [],
                "groups": [
                    system_group,
                    {
                        "name": "Stale domain label",
                        "scopes": {
                            "managedDomains": [{"id": "DOMAIN-1", "name": "Old domain name"}],
                        },
                        "fieldPermissions": {},
                    },
                ],
            },
        ))

        self.assertEqual(response.status_code, 200)
        saved_group = ProductArchiveFieldPermissionGroup.objects.get(name="Stale domain label")
        self.assertEqual(
            saved_group.scopes["managedDomains"],
            [{"id": "DOMAIN-1", "name": "Current domain"}],
        )

    def test_permission_save_keeps_unknown_domain_as_non_matching_tombstone(self):
        self.set_domains("Current domain")
        response = views.product_field_permissions(self.json_request(
            "put",
            "/api/product-archive/product-field-permissions/",
            {
                "fields": [],
                "groups": [
                    {
                        "name": views.PRODUCT_ARCHIVE_SYSTEM_ADMIN_GROUP_NAME,
                        "scopes": {},
                        "fieldPermissions": {},
                    },
                    {
                        "name": "Unknown domain id",
                        "scopes": {
                            "managedDomains": [{"id": "DOMAIN-REMOVED", "name": "Current domain"}],
                        },
                        "fieldPermissions": {},
                    },
                ],
            },
        ))

        self.assertEqual(response.status_code, 200)
        saved_group = ProductArchiveFieldPermissionGroup.objects.get(name="Unknown domain id")
        self.assertEqual(
            saved_group.scopes["managedDomains"],
            [{"id": "DOMAIN-REMOVED", "name": "Current domain"}],
        )
        self.assertEqual(
            views.managed_domain_names_from_scope_items(
                saved_group.scopes["managedDomains"],
                {"DOMAIN-1": "Current domain"},
                {"Current domain": "Current domain"},
            ),
            [],
        )
        self.assertEqual(
            views.product_permission_group_domain_names(
                saved_group,
                {"DOMAIN-1": "Current domain"},
                {"Current domain": "Current domain"},
                ["Current domain"],
            ),
            [],
        )

    def test_permission_save_discards_unknown_domain_when_current_domain_is_selected(self):
        self.set_domains("Current domain")
        response = views.product_field_permissions(self.json_request(
            "put",
            "/api/product-archive/product-field-permissions/",
            {
                "fields": [],
                "groups": [
                    {
                        "name": views.PRODUCT_ARCHIVE_SYSTEM_ADMIN_GROUP_NAME,
                        "scopes": {},
                        "fieldPermissions": {},
                    },
                    {
                        "name": "Mixed domains",
                        "scopes": {
                            "managedDomains": [
                                {"id": "DOMAIN-REMOVED", "name": "Removed domain"},
                                {"id": "DOMAIN-1", "name": "Old label"},
                            ],
                        },
                        "fieldPermissions": {},
                    },
                ],
            },
        ))

        self.assertEqual(response.status_code, 200)
        saved_group = ProductArchiveFieldPermissionGroup.objects.get(name="Mixed domains")
        self.assertEqual(
            saved_group.scopes["managedDomains"],
            [{"id": "DOMAIN-1", "name": "Current domain"}],
        )

    def test_category_save_moves_products_but_rejects_deleting_categories_in_use(self):
        admin = self.create_admin()
        previous_items = [
            {
                "id": "DOMAIN-A",
                "name": "Domain A",
                "children": [{
                    "id": "LEVEL-A",
                    "name": "Level A",
                    "children": [{"id": "CATEGORY-A", "name": "Category A"}],
                }],
            },
            {"id": "DOMAIN-B", "name": "Domain B", "children": []},
        ]
        ProductArchiveCategoryTree.objects.create(key="default", items=previous_items)
        views.upsert_product({
            "kingdeeCode": "P-CATEGORY-FULL",
            "name": "Full path",
            "productDomain": "Domain A",
            "levelTwo": "Level A",
            "category": "Category A",
        })
        views.upsert_product({
            "kingdeeCode": "P-CATEGORY-LEVEL",
            "name": "Level path",
            "productDomain": "Domain A",
            "levelTwo": "Level A",
        })
        moved_items = [
            {"id": "DOMAIN-A", "name": "Domain A", "children": []},
            {
                "id": "DOMAIN-B",
                "name": "Domain B",
                "children": [{
                    "id": "LEVEL-A",
                    "name": "Level B",
                    "children": [{"id": "CATEGORY-A", "name": "Category B"}],
                }],
            },
        ]

        move_response = views.categories(self.json_request(
            "put",
            "/api/product-archive/categories/",
            {"items": moved_items},
            admin.user_id,
        ))

        self.assertEqual(move_response.status_code, 200)
        full_product = ProductArchiveProduct.objects.get(kingdee_code="P-CATEGORY-FULL")
        level_product = ProductArchiveProduct.objects.get(kingdee_code="P-CATEGORY-LEVEL")
        self.assertEqual(
            (full_product.product_domain, full_product.level_two, full_product.category),
            ("Domain B", "Level B", "Category B"),
        )
        self.assertEqual(
            (level_product.product_domain, level_product.level_two, level_product.category),
            ("Domain B", "Level B", ""),
        )
        self.assertIsNotNone(full_product.category_node_id)
        self.assertIsNotNone(level_product.category_node_id)

        removed_level_items = [
            {"id": "DOMAIN-A", "name": "Domain A", "children": []},
            {"id": "DOMAIN-B", "name": "Domain B", "children": []},
        ]
        remove_response = views.categories(self.json_request(
            "put",
            "/api/product-archive/categories/",
            {"items": removed_level_items},
            admin.user_id,
        ))

        self.assertEqual(remove_response.status_code, 409)
        for product in ProductArchiveProduct.objects.filter(kingdee_code__in=["P-CATEGORY-FULL", "P-CATEGORY-LEVEL"]):
            expected_category = "Category B" if product.kingdee_code == "P-CATEGORY-FULL" else ""
            self.assertEqual(
                (product.product_domain, product.level_two, product.category),
                ("Domain B", "Level B", expected_category),
            )
            self.assertIsNotNone(product.category_node_id)

    def test_category_recovery_matches_names_when_category_order_changed(self):
        source_items = [{
            "id": "DOMAIN-OLD",
            "name": "自制设备",
            "children": [{
                "id": "LEVEL-OLD",
                "name": "2教室板书系列",
                "children": [
                    {"id": "SINGLE-OLD", "name": "1单板产品"},
                    {"id": "SLIDE-OLD", "name": "2推拉产品"},
                    {"id": "SCREEN-OLD", "name": "3大屏组合产品"},
                ],
            }],
        }]
        current_items = [{
            "id": "DOMAIN-CURRENT",
            "name": "自制设备",
            "children": [{
                "id": "LEVEL-CURRENT",
                "name": "教室板书系列",
                "children": [
                    {"id": "SCREEN-CURRENT", "name": "大屏组合板产品"},
                    {"id": "SLIDE-CURRENT", "name": "推拉书写板产品"},
                    {"id": "SINGLE-CURRENT", "name": "单书写板产品"},
                ],
            }],
        }]

        mapping = map_source_category_paths(source_items, current_items)

        self.assertEqual(
            mapping[("自制设备", "2教室板书系列", "1单板产品")],
            ("自制设备", "教室板书系列", "单书写板产品"),
        )
        self.assertEqual(
            mapping[("自制设备", "2教室板书系列", "3大屏组合产品")],
            ("自制设备", "教室板书系列", "大屏组合板产品"),
        )

    def test_duplicate_posts_reject_without_overwriting_existing_records(self):
        admin = self.create_admin()
        self.set_domains("Domain A")
        views.upsert_product({
            "kingdeeCode": "P-DUP",
            "code": "KD-ORIGINAL",
            "name": "Original product",
            "productDomain": "Domain A",
        })
        duplicate_product_id = self.product_pk("P-DUP")
        views.upsert_parameter({
            "id": "SP-DUP",
            "bid": "Original shared bid",
            "tender": "Original shared tender",
            "scheme": "Original shared scheme",
        })
        views.upsert_product_parameter({
            "id": "PP-DUP",
            "productId": duplicate_product_id,
            "bid": "Original product bid",
            "tender": "Original product tender",
            "scheme": "Original product scheme",
        })
        views.upsert_certificate({
            "id": "CERT-DUP",
            "name": "Original certificate",
            "type": "CCC证书",
            "previewUrl": "data:application/pdf;base64,JVBERi0x",
            "previewFileName": "original.pdf",
            "previewFileType": "application/pdf",
        })

        product_response = views.products(self.json_request(
            "post",
            "/api/product-archive/products/",
            {
                "kingdeeCode": "P-DUP",
                "name": "Overwritten product",
                "productDomain": "Domain A",
            },
            admin.user_id,
        ))
        parameter_response = views.parameters(self.json_request(
            "post",
            "/api/product-archive/parameters/",
            {"id": "SP-DUP", "bid": "Overwritten shared bid"},
            admin.user_id,
        ))
        product_parameter_response = views.product_parameters(self.json_request(
            "post",
            "/api/product-archive/product-parameters/",
            {"id": "PP-DUP", "productId": duplicate_product_id, "bid": "Overwritten product bid"},
            admin.user_id,
        ))
        certificate_response = views.certificates(self.json_request(
            "post",
            "/api/product-archive/certificates/",
            {
                "id": "CERT-DUP",
                "name": "Overwritten certificate",
                "type": "CCC证书",
                "previewUrl": "data:application/pdf;base64,JVBERi0x",
                "previewFileName": "overwritten.pdf",
                "previewFileType": "application/pdf",
            },
            admin.user_id,
        ))

        cases = (
            (
                "product",
                product_response,
                ProductArchiveProduct.objects.get(kingdee_code="P-DUP").name,
                "Original product",
            ),
            (
                "shared parameter",
                parameter_response,
                ProductArchiveParameter.objects.get(code="SP-DUP").bid,
                "Original shared bid",
            ),
            (
                "product parameter",
                product_parameter_response,
                ProductArchiveProductParameter.objects.get(code="PP-DUP").bid,
                "Original product bid",
            ),
            (
                "certificate",
                certificate_response,
                ProductArchiveCertificate.objects.get(code="CERT-DUP").name,
                "Original certificate",
            ),
        )
        for label, response, saved_value, expected_value in cases:
            with self.subTest(resource=label):
                self.assertEqual((response.status_code, saved_value), (409, expected_value))

    def test_scheme_parameter_is_optional_for_shared_and_product_parameters(self):
        admin = self.create_admin()
        self.set_domains("Domain A")
        views.upsert_product({
            "kingdeeCode": "P-SCHEME-OPTIONAL",
            "code": "KD-SCHEME-OPTIONAL",
            "name": "方案参数可选产品",
            "productDomain": "Domain A",
        })
        optional_product_id = self.product_pk("P-SCHEME-OPTIONAL")

        shared_response = views.parameters(self.json_request(
            "post",
            "/api/product-archive/parameters/",
            {
                "id": "SP-SCHEME-OPTIONAL",
                "bid": "投标参数",
                "tender": "招标参数",
                "scheme": "",
            },
            admin.user_id,
        ))
        product_response = views.product_parameters(self.json_request(
            "post",
            "/api/product-archive/product-parameters/",
            {
                "id": "PP-SCHEME-OPTIONAL",
                "productId": optional_product_id,
                "bid": "投标参数",
                "tender": "招标参数",
                "scheme": "",
            },
            admin.user_id,
        ))

        self.assertEqual(shared_response.status_code, 201)
        self.assertEqual(product_response.status_code, 201)
        self.assertEqual(ProductArchiveParameter.objects.get(code="SP-SCHEME-OPTIONAL").scheme, "")
        self.assertEqual(ProductArchiveProductParameter.objects.get(code="PP-SCHEME-OPTIONAL").scheme, "")

    def test_product_list_uses_canonical_kingdee_code_and_parameter_preview(self):
        product = ProductArchiveProduct.objects.create(
            kingdee_code="KD-LIST-LEGACY",
            name="Legacy list product",
            product_domain="Domain A",
            payload={
                "kingdeeCode": "P-LIST-LEGACY",
                "code": "KD-LIST-LEGACY",
                "name": "Legacy list product",
                "productDomain": "Domain A",
            },
        )
        ProductArchiveProductParameter.objects.create(
            code="PP-LIST-LEGACY-1",
            product=product,
            scheme="方案参数 1",
            tender="招标参数 1",
            bid="投标参数 1",
        )
        second_product = ProductArchiveProduct.objects.create(
            kingdee_code="KD-LIST-LEGACY-2",
            name="Legacy list product 2",
            product_domain="Domain A",
            payload={
                "kingdeeCode": "P-LIST-LEGACY-2",
                "code": "KD-LIST-LEGACY-2",
                "name": "Legacy list product 2",
                "productDomain": "Domain A",
            },
        )
        ProductArchiveProductParameter.objects.create(
            code="PP-LIST-LEGACY-2",
            product=second_product,
            scheme="方案参数 2",
            tender="招标参数 2",
            bid="投标参数 2",
        )

        payload = views.product_list_to_dict(product)
        # Product parameter previews and commodity ownership are independent
        # relations, each loaded once for the whole page.
        with self.assertNumQueries(2):
            list_payloads = views.product_list_to_dicts([product, second_product], ensure_thumbnails=False)
        with self.assertNumQueries(1):
            hidden_commodity_payloads = views.product_list_to_dicts(
                [product, second_product],
                field_permissions={"commodityInfo": "hidden"},
                ensure_thumbnails=False,
            )

        self.assertEqual(payload["kingdeeCode"], "KD-LIST-LEGACY")
        self.assertNotIn("code", payload)
        self.assertEqual(len(payload["parameterPreviewRows"]), 1)
        self.assertEqual(payload["parameterPreviewRows"][0]["scheme"], "方案参数 1")
        self.assertEqual([item["kingdeeCode"] for item in list_payloads], ["KD-LIST-LEGACY", "KD-LIST-LEGACY-2"])
        self.assertEqual([item["parameterPreviewRows"][0]["scheme"] for item in list_payloads], ["方案参数 1", "方案参数 2"])
        self.assertTrue(all("commodity" not in item for item in hidden_commodity_payloads))

    def test_product_collection_search_uses_only_canonical_kingdee_column(self):
        products = [
            ProductArchiveProduct.objects.create(
                kingdee_code="KD-PAYLOAD-CODE",
                name="历史代码字段产品",
                product_domain="Domain A",
                payload={"code": "KD-PAYLOAD-CODE"},
            ),
            ProductArchiveProduct.objects.create(
                kingdee_code="KD-CANONICAL-SOURCE-ROW",
                name="历史来源代码产品",
                product_domain="Domain A",
                payload={"sourceKingdee": "KD-SOURCE-KINGDEE"},
            ),
            ProductArchiveProduct.objects.create(
                kingdee_code="KD-PAYLOAD-KINGDEE",
                name="历史标准代码产品",
                product_domain="Domain A",
                payload={"kingdeeCode": "KD-PAYLOAD-KINGDEE"},
            ),
        ]

        for product in products:
            with self.subTest(code=product.kingdee_code):
                keyword = product.kingdee_code
                response = views.products(self.get_request(
                    f"/api/product-archive/products/?q={keyword}&page=1&pageSize=20",
                ))
                data = self.response_json(response)
                self.assertEqual(response.status_code, 200)
                self.assertEqual([item["id"] for item in data["items"]], [product.pk])
                self.assertEqual(data["items"][0]["kingdeeCode"], keyword)

        code_response = views.products(self.get_request(
            "/api/product-archive/products/?code=KD-SOURCE-KINGDEE&page=1&pageSize=20",
        ))
        self.assertEqual(code_response.status_code, 200)
        self.assertEqual([item["id"] for item in self.response_json(code_response)["items"]], [])

    def test_product_list_payload_includes_price_and_archive_fields_without_leaking_hidden_values(self):
        product = ProductArchiveProduct.objects.create(
            kingdee_code="P-LIST-VIEWS",
            name="List views product",
            product_domain="Domain A",
            payload={
                "configInfo": "标准配置",
                "packageInfo": "木架包装",
                "packageSize": {"length": "120", "width": "70", "height": "90"},
                "productSize": {"length": "110", "width": "65", "height": "85"},
                "grossWeight": "65.5",
                "netWeight": "50",
                "sizeImage": "https://example.com/size.jpg",
                "hasDebuggingFee": True,
                "debuggingFee": "88.50",
                "hasInstallationFee": False,
                "installationFee": "100",
                "introductionVideo": {
                    "url": "/files/product_archive/product_videos/demo.mp4",
                    "fileName": "产品介绍.mp4",
                    "fileType": "video/mp4",
                    "size": 1024,
                },
                "priceInfo": {
                    "bomPrice": 100,
                    "a0Factor": 0.8,
                    "a1Factor": 0.9,
                    "a1Approved": 140,
                    "salespersonFactor": 0.8,
                    "dealerFactor": 0.9,
                    "budgetFactor": 0.9,
                    "marketFactor": 0.8,
                    "bomLink": "https://example.com/bom",
                    "costDescription": "仅用于成本核算",
                },
                "documentUrls": {
                    "brochure": "https://example.com/brochure.pdf",
                    "render": "https://example.com/render.jpg",
                    "productManual": "https://example.com/product-manual.pdf",
                },
            },
        )

        payload = views.product_list_to_dict(product)
        filtered_payload = views.product_list_to_dict(product, field_permissions={
            "priceInfo.budgetAuto": "hidden",
            "documentUrls.render": "hidden",
            "configInfo": "hidden",
            "sizeImage": "hidden",
            "introductionVideo": "hidden",
        })

        self.assertEqual(payload["priceInfo"]["bomPrice"], 100)
        self.assertEqual(payload["priceInfo"]["a1Approved"], 140)
        self.assertEqual(payload["priceInfo"]["salespersonAuto"], 180)
        self.assertEqual(payload["priceInfo"]["budgetAuto"], 230)
        self.assertEqual(payload["priceInfo"]["marketAuto"], 290)
        self.assertEqual(payload["priceInfo"]["bomLink"], "https://example.com/bom")
        self.assertEqual(payload["priceInfo"]["costDescription"], "仅用于成本核算")
        self.assertEqual(payload["documentUrls"]["brochure"], "https://example.com/brochure.pdf")
        self.assertEqual(payload["documentUrls"]["productManual"], "https://example.com/product-manual.pdf")
        self.assertEqual(payload["configInfo"], "标准配置")
        self.assertEqual(payload["packageInfo"], "木架包装")
        self.assertEqual(payload["packageSize"]["length"], "120")
        self.assertEqual(payload["productSize"]["width"], "65")
        self.assertEqual(payload["grossWeight"], "65.5")
        self.assertEqual(payload["netWeight"], "50")
        self.assertEqual(payload["sizeImageThumb"], f"/api/product-archive/products/{product.pk}/image/?slot=size&variant=thumbnail")
        self.assertTrue(payload["hasDebuggingFee"])
        self.assertEqual(payload["debuggingFee"], "88.5")
        self.assertFalse(payload["hasInstallationFee"])
        self.assertEqual(payload["installationFee"], "")
        self.assertNotIn("introductionVideo", payload)
        self.assertEqual(payload["introductionVideoSummary"]["fileName"], "产品介绍.mp4")
        readonly_payload = views.product_list_to_dict(product, field_permissions={
            "priceInfo.bomLink": "readonly",
            "priceInfo.costDescription": "readonly",
        })
        self.assertEqual(readonly_payload["priceInfo"]["bomLink"], "https://example.com/bom")
        self.assertEqual(readonly_payload["priceInfo"]["costDescription"], "仅用于成本核算")
        self.assertNotIn("budgetAuto", filtered_payload["priceInfo"])
        self.assertNotIn("render", filtered_payload["documentUrls"])
        self.assertNotIn("configInfo", filtered_payload)
        self.assertNotIn("sizeImageThumb", filtered_payload)
        self.assertNotIn("introductionVideoSummary", filtered_payload)
        self.assertEqual(filtered_payload["priceInfo"]["bomPrice"], 100)
        self.assertEqual(filtered_payload["documentUrls"]["brochure"], "https://example.com/brochure.pdf")

        hidden_text_payload = views.product_list_to_dict(product, field_permissions={
            "priceInfo.bomLink": "hidden",
            "priceInfo.costDescription": "hidden",
        })
        self.assertNotIn("bomLink", hidden_text_payload["priceInfo"])
        self.assertNotIn("costDescription", hidden_text_payload["priceInfo"])

    def test_client_internal_id_cannot_cross_domain_scope(self):
        self.set_domains("Domain A", "Domain B")
        editor = self.create_domain_editor("Domain A", "Domain B")
        views.upsert_product({
            "kingdeeCode": "P-CROSS-DOMAIN",
            "code": "KD-SECRET",
            "name": "Domain B secret",
            "productDomain": "Domain B",
        })

        response = views.products(self.json_request(
            "post",
            "/api/product-archive/products/",
            {
                "kingdeeCode": "P-CROSS-DOMAIN",
                "kingdeeCode": "KD-HIJACKED",
                "name": "Moved into Domain A",
                "productDomain": "Domain A",
            },
            editor.user_id,
        ))

        saved = ProductArchiveProduct.objects.get(kingdee_code="P-CROSS-DOMAIN")
        self.assertEqual(response.status_code, 201)
        created_id = self.response_json(response)["item"]["id"]
        self.assertIsInstance(created_id, int)
        self.assertNotEqual(created_id, saved.pk)
        self.assertEqual(saved.product_domain, "Domain B")
        self.assertEqual(saved.name, "Domain B secret")
        self.assertEqual(saved.kingdee_code, "P-CROSS-DOMAIN")
        created = ProductArchiveProduct.objects.get(pk=created_id)
        self.assertEqual(created.product_domain, "Domain A")
        self.assertEqual(created.kingdee_code, "KD-HIJACKED")

    def test_product_patch_preserves_unspecified_and_nested_fields(self):
        admin = self.create_admin()
        self.set_domains("Domain A")
        views.upsert_product({
            "kingdeeCode": "P-PATCH",
            "code": "KD-PATCH",
            "name": "Before",
            "shortName": "Keep short name",
            "model": "MODEL-1",
            "brand": "Brand A",
            "productDomain": "Domain A",
            "documentUrls": {"brochure": "https://example.com/brochure.pdf"},
            "priceInfo": {"a0Factor": 1.2, "a1Approved": 10},
        })
        product_id = self.product_pk("P-PATCH")
        original_price_info = dict(ProductArchiveProduct.objects.get(pk=product_id).payload.get("priceInfo", {}))

        response = views.product_detail(
            self.json_request(
                "patch",
                f"/api/product-archive/products/{product_id}/",
                {"name": "After", "priceInfo": {"a1Approved": 99}},
                admin.user_id,
            ),
            product_id,
        )

        saved = ProductArchiveProduct.objects.get(kingdee_code="P-PATCH")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(saved.name, "After")
        self.assertEqual(saved.short_name, "Keep short name")
        self.assertEqual(saved.model, "MODEL-1")
        self.assertEqual(saved.brand, "Brand A")
        self.assertEqual(saved.product_domain, "Domain A")
        self.assertEqual(saved.kingdee_code, "P-PATCH")
        self.assertNotIn("code", saved.payload)
        self.assertEqual(saved.payload.get("documentUrls"), {"brochure": "https://example.com/brochure.pdf"})
        self.assertEqual(saved.payload.get("priceInfo"), {**original_price_info, "a1Approved": 99})

    def test_shared_parameter_patch_preserves_unspecified_fields(self):
        admin = self.create_admin()
        views.upsert_parameter({
            "id": "SP-PATCH",
            "bid": "Before bid",
            "tender": "Keep tender",
            "scheme": "Keep scheme",
            "tag": "Keep tag",
            "note": "Keep note",
        })

        response = views.parameter_detail(
            self.json_request(
                "patch",
                "/api/product-archive/parameters/SP-PATCH/",
                {"bid": "After bid"},
                admin.user_id,
            ),
            "SP-PATCH",
        )

        saved = ProductArchiveParameter.objects.get(code="SP-PATCH")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(saved.bid, "After bid")
        self.assertEqual(saved.tender, "Keep tender")
        self.assertEqual(saved.scheme, "Keep scheme")
        self.assertEqual(saved.tag, "Keep tag")
        self.assertEqual(saved.note, "Keep note")

    def test_product_parameter_patch_preserves_binding_and_unspecified_fields(self):
        admin = self.create_admin()
        views.upsert_product({"kingdeeCode": "P-PP-PATCH", "name": "Product", "productDomain": "Domain A"})
        product_id = self.product_pk("P-PP-PATCH")
        views.upsert_parameter({"id": "SP-SOURCE", "bid": "Shared"})
        views.upsert_product_parameter({
            "id": "PP-PATCH",
            "productId": product_id,
            "sourceParameterId": "SP-SOURCE",
            "bid": "Before bid",
            "tender": "Keep tender",
            "scheme": "Keep scheme",
            "note": "Keep note",
        })

        response = views.product_parameter_detail(
            self.json_request(
                "patch",
                "/api/product-archive/product-parameters/PP-PATCH/",
                {"bid": "After bid"},
                admin.user_id,
            ),
            "PP-PATCH",
        )

        saved = ProductArchiveProductParameter.objects.get(code="PP-PATCH")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(saved.product_id, product_id)
        self.assertEqual(saved.source_parameter_id, "SP-SOURCE")
        self.assertEqual(saved.bid, "After bid")
        self.assertEqual(saved.tender, "Keep tender")
        self.assertEqual(saved.scheme, "Keep scheme")
        self.assertEqual(saved.note, "Keep note")

    def test_certificate_patch_preserves_attachment_and_unspecified_fields(self):
        admin = self.create_admin()
        views.upsert_certificate({
            "id": "CERT-PATCH",
            "name": "Before",
            "type": "CCC证书",
            "previewUrl": "data:application/pdf;base64,JVBERi0x",
            "previewFileName": "keep.pdf",
            "previewFileType": "application/pdf",
            "expireDate": "2099-12-31",
            "note": "Keep payload note",
        })

        response = views.certificate_detail(
            self.json_request(
                "patch",
                "/api/product-archive/certificates/CERT-PATCH/",
                {"name": "After"},
                admin.user_id,
            ),
            "CERT-PATCH",
        )

        saved = ProductArchiveCertificate.objects.get(code="CERT-PATCH")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(saved.name, "After")
        self.assertEqual(saved.preview_url, "data:application/pdf;base64,JVBERi0x")
        self.assertEqual(saved.preview_file_name, "keep.pdf")
        self.assertEqual(saved.preview_file_type, "application/pdf")
        self.assertEqual(saved.expire_date, "2099-12-31")
        self.assertEqual(saved.payload.get("note"), "Keep payload note")

    def test_put_cannot_implicitly_restore_soft_deleted_records(self):
        admin = self.create_admin()
        self.set_domains("Domain A")
        product = views.upsert_product({
            "kingdeeCode": "P-DELETED",
            "name": "Deleted product",
            "productDomain": "Domain A",
        })
        parameter = views.upsert_parameter({
            "id": "SP-DELETED",
            "bid": "Deleted shared parameter",
        })
        product_parameter = views.upsert_product_parameter({
            "id": "PP-DELETED",
            "productId": product.pk,
            "bid": "Deleted product parameter",
        })
        certificate = views.upsert_certificate({
            "id": "CERT-DELETED",
            "name": "Deleted certificate",
            "type": "CCC证书",
            "previewUrl": "data:application/pdf;base64,JVBERi0x",
            "previewFileName": "deleted.pdf",
            "previewFileType": "application/pdf",
        })
        now = timezone.now()
        ProductArchiveProduct.objects.filter(pk=product.pk).update(deleted_at=now)
        ProductArchiveParameter.objects.filter(pk=parameter.pk).update(deleted_at=now)
        ProductArchiveProductParameter.objects.filter(pk=product_parameter.pk).update(deleted_at=now)
        ProductArchiveCertificate.objects.filter(pk=certificate.pk).update(deleted_at=now)

        responses = (
            (
                "product",
                views.product_detail(
                    self.json_request(
                        "put",
                        f"/api/product-archive/products/{product.pk}/",
                        {"kingdeeCode": "P-DELETED", "name": "Updated", "productDomain": "Domain A"},
                        admin.user_id,
                    ),
                    product.pk,
                ),
                ProductArchiveProduct,
                {"pk": product.pk},
            ),
            (
                "shared parameter",
                views.parameter_detail(
                    self.json_request(
                        "put",
                        "/api/product-archive/parameters/SP-DELETED/",
                        {"id": "SP-DELETED", "bid": "Updated"},
                        admin.user_id,
                    ),
                    "SP-DELETED",
                ),
                ProductArchiveParameter,
                {"code": "SP-DELETED"},
            ),
            (
                "product parameter",
                views.product_parameter_detail(
                    self.json_request(
                        "put",
                        "/api/product-archive/product-parameters/PP-DELETED/",
                        {"id": "PP-DELETED", "productId": product.pk, "bid": "Updated"},
                        admin.user_id,
                    ),
                    "PP-DELETED",
                ),
                ProductArchiveProductParameter,
                {"code": "PP-DELETED"},
            ),
            (
                "certificate",
                views.certificate_detail(
                    self.json_request(
                        "put",
                        "/api/product-archive/certificates/CERT-DELETED/",
                        {
                            "id": "CERT-DELETED",
                            "name": "Updated",
                            "type": "CCC证书",
                            "previewUrl": "data:application/pdf;base64,JVBERi0x",
                            "previewFileName": "deleted.pdf",
                            "previewFileType": "application/pdf",
                        },
                        admin.user_id,
                    ),
                    "CERT-DELETED",
                ),
                ProductArchiveCertificate,
                {"code": "CERT-DELETED"},
            ),
        )

        for label, response, model, lookup in responses:
            with self.subTest(resource=label):
                saved = model.objects.get(**lookup)
                self.assertTrue(400 <= response.status_code < 500)
                self.assertIsNotNone(saved.deleted_at)

    def test_history_is_filtered_and_writes_are_checked_by_product_domain(self):
        self.set_domains("Domain A", "Domain B")
        editor = self.create_domain_editor("Domain A", "Domain B")
        views.upsert_product({"kingdeeCode": "P-A", "name": "Visible", "productDomain": "Domain A"})
        views.upsert_product({"kingdeeCode": "P-B", "name": "Hidden", "productDomain": "Domain B"})
        product_a_id = self.product_pk("P-A")
        product_b_id = self.product_pk("P-B")
        views.upsert_history({
            "id": "H-A",
            "targetType": "product",
            "targetId": product_a_id,
            "action": "Visible history",
        })
        views.upsert_history({
            "id": "H-B",
            "targetType": "product",
            "targetId": product_b_id,
            "action": "Hidden history",
        })

        list_response = views.history(self.get_request(
            "/api/product-archive/history/?targetType=product",
            editor.user_id,
        ))
        create_response = views.history(self.json_request(
            "post",
            "/api/product-archive/history/",
            {
                "id": "H-B-FORGED",
                "targetType": "product",
                "targetId": product_b_id,
                "action": "Unauthorized history",
            },
            editor.user_id,
        ))

        self.assertEqual(list_response.status_code, 200)
        target_ids = [item["targetId"] for item in self.response_json(list_response)["items"]]
        self.assertEqual(target_ids, [str(product_a_id)])
        self.assert_client_error(create_response)
        self.assertFalse(ProductArchiveHistory.objects.filter(code="H-B-FORGED").exists())

    def test_history_post_uses_server_owned_identity_actor_and_time(self):
        admin = self.create_admin(user_id="U-HISTORY-ADMIN", name="History Admin")
        self.set_domains("Domain A")
        views.upsert_product({"kingdeeCode": "P-HISTORY", "name": "Product", "productDomain": "Domain A"})
        history_product_id = self.product_pk("P-HISTORY")
        forged_time = "1900-01-01 00:00:00"
        forged_created_at = "1900-01-01T00:00:00Z"

        response = views.history(self.json_request(
            "post",
            "/api/product-archive/history/",
            {
                "id": "H-FORGED",
                "targetType": "product",
                "targetId": history_product_id,
                "action": "Manual note",
                "operator": "Forged Operator",
                "actorUserId": "U-FORGED",
                "actorName": "Forged Actor",
                "time": forged_time,
                "createdAt": forged_created_at,
            },
            admin.user_id,
        ))

        if response.status_code == 405:
            self.assertFalse(ProductArchiveHistory.objects.filter(code="H-FORGED").exists())
            self.assertFalse(ProductArchiveHistory.objects.filter(action="Manual note").exists())
            return

        self.assertEqual(response.status_code, 201)
        item = self.response_json(response)["item"]
        self.assertNotEqual(item["id"], "H-FORGED")
        self.assertEqual(item["actorUserId"], admin.user_id)
        self.assertEqual(item["actorName"], admin.name)
        self.assertIn(item["operator"], (admin.user_id, admin.name))
        self.assertNotEqual(item["time"], forged_time)
        self.assertNotEqual(item["createdAt"], forged_created_at)
        self.assertFalse(ProductArchiveHistory.objects.filter(code="H-FORGED").exists())
        saved = ProductArchiveHistory.objects.get(code=item["id"])
        self.assertNotEqual(saved.payload.get("createdAt"), forged_created_at)
        self.assertEqual(saved.payload.get("actorUserId"), admin.user_id)

    def test_replace_all_rejects_missing_collections_without_mutating_data(self):
        admin = self.create_admin()
        self.set_domains("Domain A")
        views.upsert_product({"kingdeeCode": "P-KEEP", "name": "Keep", "productDomain": "Domain A"})

        response = views.replace_all(self.json_request(
            "post",
            "/api/product-archive/replace-all/",
            {
                "products": [{"kingdeeCode": "P-NEW", "name": "New", "productDomain": "Domain A"}],
                # parameters is intentionally omitted.
                "certificates": [],
                "history": [],
                "categories": ProductArchiveCategoryTree.objects.get(key="default").items,
            },
            admin.user_id,
        ))

        self.assertEqual(response.status_code, 400)
        self.assertTrue(ProductArchiveProduct.objects.filter(kingdee_code="P-KEEP", name="Keep").exists())
        self.assertFalse(ProductArchiveProduct.objects.filter(kingdee_code="P-NEW").exists())

    def test_replace_all_never_deletes_products_outside_the_callers_domain(self):
        categories = self.set_domains("Domain A", "Domain B")
        editor = self.create_domain_editor("Domain A", "Domain B")
        views.upsert_product({"kingdeeCode": "P-A-OLD", "name": "Old A", "productDomain": "Domain A"})
        views.upsert_product({"kingdeeCode": "P-B-KEEP", "name": "Keep B", "productDomain": "Domain B"})

        response = views.replace_all(self.json_request(
            "post",
            "/api/product-archive/replace-all/",
            {
                "products": [{"kingdeeCode": "P-A-NEW", "name": "New A", "productDomain": "Domain A"}],
                "parameters": [],
                "certificates": [],
                "history": [],
                "categories": categories,
            },
            editor.user_id,
        ))

        self.assertIn(response.status_code, (200, 403))
        self.assertTrue(ProductArchiveProduct.objects.filter(
            kingdee_code="P-B-KEEP",
            name="Keep B",
            product_domain="Domain B",
        ).exists())
        if response.status_code == 200:
            self.assertFalse(ProductArchiveProduct.objects.filter(kingdee_code="P-A-OLD").exists())
            self.assertTrue(ProductArchiveProduct.objects.filter(
                kingdee_code="P-A-NEW",
                name="New A",
                product_domain="Domain A",
            ).exists())

    def test_hidden_product_code_does_not_leak_from_any_product_serializer(self):
        self.set_domains("Domain A")
        employee = Employee.objects.create(user_id="U-CODE-HIDDEN", name="Code Hidden")
        ProductArchiveFieldPermissionGroup.objects.create(
            name="Hide product code",
            scopes={"employees": [{"id": employee.user_id, "name": employee.name}]},
            field_permissions={"name": "readonly", "code": "hidden"},
        )
        views.upsert_product({
            "kingdeeCode": "P-INTERNAL",
            "code": "KD-SECRET",
            "kingdeeCode": "KD-SECRET",
            "name": "Visible name",
            "productDomain": "Domain A",
        })

        list_response = views.products(self.get_request(
            "/api/product-archive/products/",
            employee.user_id,
        ))
        detail_response = views.product_detail(
            self.get_request(f"/api/product-archive/products/{self.product_pk('KD-SECRET')}/", employee.user_id),
            self.product_pk("KD-SECRET"),
        )
        bootstrap_response = views.bootstrap(self.get_request(
            "/api/product-archive/bootstrap/",
            employee.user_id,
        ))

        self.assertEqual(list_response.status_code, 200)
        self.assertEqual(detail_response.status_code, 200)
        self.assertEqual(bootstrap_response.status_code, 200)
        product_payloads = (
            self.response_json(list_response)["items"][0],
            self.response_json(detail_response)["item"],
            self.response_json(bootstrap_response)["products"][0],
        )
        for product_payload in product_payloads:
            with self.subTest(serializer=product_payload):
                self.assertEqual(product_payload["id"], self.product_pk("KD-SECRET"))
                self.assertNotIn("code", product_payload)
                self.assertNotIn("kingdeeCode", product_payload)

    def test_initial_bootstrap_does_not_generate_all_product_thumbnails(self):
        self.set_domains("Domain A")
        views.upsert_product({
            "kingdeeCode": "P-FAST-BOOT",
            "name": "Fast bootstrap product",
            "productDomain": "Domain A",
            "imageData": "/files/product_archive/product_images/fast.png",
        })

        with patch("product_archive.views.ensure_product_thumbnails") as ensure_mock:
            response = views.bootstrap(self.get_request("/api/product-archive/bootstrap/?initial=1"))

        self.assertEqual(response.status_code, 200)
        ensure_mock.assert_not_called()
        payload = self.response_json(response)
        self.assertTrue(payload["loaded"]["products"])
        self.assertFalse(payload["loaded"]["productDetails"])
        self.assertEqual(payload["products"][0]["id"], self.product_pk("P-FAST-BOOT"))
        self.assertNotIn("imageData", payload["products"][0])
        self.assertNotIn("imageThumb", payload["products"][0])
        self.assertNotIn("priceInfo", payload["products"][0])
        self.assertNotIn("parameterPreviewRows", payload["products"][0])

    def test_full_product_projection_batches_commodity_and_optional_relations(self):
        products = [
            ProductArchiveProduct.objects.create(
                kingdee_code=f"P-BATCH-{index}",
                name=f"Batch {index}",
                product_domain="Domain A",
            )
            for index in range(12)
        ]
        commodity = ProductArchiveCommodity.objects.create(
            short_name="批量商品",
            name="批量商品名称",
        )
        field = ProductArchiveCommodityField.objects.create(
            commodity=commodity,
            name="长度",
        )
        option = ProductArchiveCommodityOption.objects.create(
            field=field,
            label="1.2m",
        )
        ProductArchiveCommodityProduct.objects.create(
            commodity=commodity,
            product=products[0],
        )
        ProductArchiveProductCommodityValue.objects.create(
            product=products[0],
            field=field,
            option=option,
        )
        optional_group = ProductArchiveProductOptionalGroup.objects.create(
            product=products[0],
            name="控制屏",
        )
        ProductArchiveProductOptionalItem.objects.create(
            group=optional_group,
            option_product=products[1],
            quantity="2",
        )

        product_rows = list(ProductArchiveProduct.objects.filter(pk__in=[item.pk for item in products]))
        with CaptureQueriesContext(connection) as queries:
            payloads = views.products_to_dict(product_rows)

        # Commodity attributes add one batched representative-product query;
        # the query count remains fixed as the product count grows.
        self.assertLessEqual(len(queries), 7)
        payload_by_id = {item["id"]: item for item in payloads}
        self.assertEqual(payload_by_id[products[0].pk]["commodity"]["id"], commodity.pk)
        self.assertEqual(
            payload_by_id[products[0].pk]["commodityValues"],
            {field.key: option.key},
        )
        self.assertEqual(payload_by_id[products[0].pk]["optionalProductIds"], [products[1].pk])
        list_payloads = views.product_list_to_dicts(product_rows, ensure_thumbnails=False)
        list_payload_by_id = {item["id"]: item for item in list_payloads}
        self.assertEqual(
            list_payload_by_id[products[0].pk]["commodity"]["fields"],
            [{
                "key": field.key,
                "name": "长度",
                "enabled": True,
                "sortOrder": 0,
                "valueOptionKey": option.key,
                "value": "1.2m",
            }],
        )
        hidden_commodity_payloads = views.product_list_to_dicts(
            product_rows,
            field_permissions={"commodityInfo": "hidden"},
            ensure_thumbnails=False,
        )
        self.assertTrue(all("commodity" not in item for item in hidden_commodity_payloads))

    def test_product_list_paginates_filters_and_returns_bounded_thumbnail_url(self):
        self.set_domains("Domain A", "Domain B")
        matching = views.upsert_product({
            "kingdeeCode": "P-PAGE-MATCH",
            "code": "KD-PAGE-MATCH",
            "name": "Alpha display",
            "model": "MODEL-ALPHA",
            "productDomain": "Domain A",
            "lifecycle": "成熟产品",
            "imageData": "/files/product_archive/product_images/alpha.png",
        })
        views.upsert_product({
            "kingdeeCode": "P-PAGE-OTHER",
            "code": "KD-PAGE-OTHER",
            "name": "Alpha display other",
            "model": "MODEL-BETA",
            "productDomain": "Domain B",
            "lifecycle": "成熟产品",
        })
        views.upsert_product_parameter({
            "id": "PP-PAGE-MATCH",
            "productId": matching.pk,
            "scheme": "Needle parameter",
            "tender": "Tender",
            "bid": "Bid",
        })

        response = views.products(self.get_request(
            "/api/product-archive/products/?page=1&pageSize=1"
            "&name=Alpha&model=MODEL-ALPHA&productDomain=Domain%20A"
            "&lifecycle=%E6%88%90%E7%86%9F%E4%BA%A7%E5%93%81&parameter=Needle"
        ))

        self.assertEqual(response.status_code, 200)
        payload = self.response_json(response)
        self.assertEqual((payload["total"], payload["totalPages"]), (1, 1))
        self.assertEqual(payload["items"][0]["id"], matching.pk)
        self.assertEqual(
            payload["items"][0]["imageThumb"],
            f"/api/product-archive/products/{matching.pk}/image/?slot=cover&variant=thumbnail",
        )
        self.assertEqual(payload["items"][0]["imageData"], "")

    def test_shared_parameter_list_paginates_and_filters_by_related_product_category(self):
        self.set_domains("Domain A", "Domain B")
        views.upsert_product({"kingdeeCode": "P-PARAM-A", "name": "Product Alpha", "productDomain": "Domain A"})
        views.upsert_product({"kingdeeCode": "P-PARAM-B", "name": "Product Beta", "productDomain": "Domain B"})
        product_a_id = self.product_pk("P-PARAM-A")
        product_b_id = self.product_pk("P-PARAM-B")
        views.upsert_parameter({"id": "SP-PARAM-A", "bid": "Bid A", "tender": "Tender A", "scheme": "Scheme A"})
        views.upsert_parameter({"id": "SP-PARAM-B", "bid": "Bid B", "tender": "Tender B", "scheme": "Scheme B"})
        views.upsert_parameter({"id": "SP-PARAM-C", "bid": "Bid C", "tender": "Tender C", "scheme": "Scheme C"})
        views.upsert_product_parameter({
            "id": "PP-PARAM-A",
            "productId": product_a_id,
            "sourceParameterId": "SP-PARAM-A",
            "bid": "Bid A",
            "tender": "Tender A",
            "scheme": "Scheme A",
        })
        views.upsert_product_parameter({
            "id": "PP-PARAM-B",
            "productId": product_b_id,
            "sourceParameterId": "SP-PARAM-B",
            "bid": "Bid B",
            "tender": "Tender B",
            "scheme": "Scheme B",
        })

        page_response = views.parameters(self.get_request(
            "/api/product-archive/parameters/?page=2&pageSize=2"
        ))
        filtered_response = views.parameters(self.get_request(
            "/api/product-archive/parameters/?page=1&pageSize=20"
            "&productDomain=Domain%20A&product=Alpha"
        ))

        self.assertEqual(page_response.status_code, 200)
        page_payload = self.response_json(page_response)
        self.assertEqual((page_payload["total"], page_payload["totalPages"]), (3, 2))
        self.assertEqual(len(page_payload["items"]), 1)
        self.assertEqual(filtered_response.status_code, 200)
        filtered_payload = self.response_json(filtered_response)
        self.assertEqual(filtered_payload["total"], 1)
        self.assertEqual(filtered_payload["items"][0]["id"], "SP-PARAM-A")
        self.assertEqual(filtered_payload["items"][0]["productIds"], [product_a_id])

    def test_shared_parameter_batch_serializer_uses_one_copy_query(self):
        views.upsert_product({"kingdeeCode": "P-PARAM-BATCH", "name": "Product", "productDomain": "Domain A"})
        batch_product_id = self.product_pk("P-PARAM-BATCH")
        first = views.upsert_parameter({"id": "SP-BATCH-A", "bid": "A"})
        second = views.upsert_parameter({"id": "SP-BATCH-B", "bid": "B"})
        views.upsert_product_parameter({
            "id": "PP-BATCH-A",
            "productId": batch_product_id,
            "sourceParameterId": first.code,
            "bid": "A",
        })

        with self.assertNumQueries(1):
            payload = views.parameters_to_dicts([first, second])

        self.assertEqual(payload[0]["productIds"], [batch_product_id])
        self.assertEqual(payload[1]["productIds"], [])

        ProductArchiveProductParameter.objects.create(
            code="PP-BATCH-LEGACY",
            source_parameter=second,
            payload={"productId": str(batch_product_id)},
        )
        with self.assertNumQueries(1):
            payload = views.parameters_to_dicts([first, second])
        self.assertEqual(payload[1]["productIds"], [batch_product_id])

    def test_detail_can_omit_external_bom_and_keep_related_records(self):
        self.set_domains("Domain A")
        product = ProductArchiveProduct.objects.create(
            name="Detail", product_domain="Domain A",
            payload={"bomRows": [{"id": "old-bom"}], "bomCombinationRows": [{"id": "old-combination"}]},
        )
        other = ProductArchiveProduct.objects.create(name="Other", product_domain="Domain A")
        source = ProductArchiveParameter.objects.create(code="SP-DETAIL", scheme="Shared")
        ProductArchiveProductParameter.objects.create(
            code="PP-DETAIL", product=product, source_parameter=source, scheme="Copy",
        )
        certificate = ProductArchiveCertificate.objects.create(code="CERT-DETAIL")
        views.sync_certificate_product_bindings(certificate, [product.pk, other.pk], str(other.pk))
        ProductArchiveCertificate.objects.create(code="CERT-OTHER", owner_product_id=other.pk)
        path = f"/api/product-archive/products/{product.pk}/"
        from . import bom_split

        with (
            patch.object(bom_split, "external", return_value=True),
            patch.object(bom_split, "browser_permissions", return_value={"canView": True}) as bom_permissions,
            patch.object(bom_split, "browser_product_bom", return_value={
                "bomRows": [{"id": 1}], "bomCombinationRows": [{"id": 2}],
            }) as bom,
        ):
            response = views.product_detail(self.get_request(path + "?includeBom=0"), product.pk)
            self.assertEqual(response.status_code, 200)
            item = self.response_json(response)["item"]
            self.assertNotIn("bomRows", item)
            self.assertNotIn("bomCombinationRows", item)
            bom_permissions.assert_not_called()
            bom.assert_not_called()

            response = views.product_detail(self.get_request(path), product.pk)
            self.assertEqual(response.status_code, 200)
            legacy_item = self.response_json(response)["item"]
            self.assertEqual(legacy_item["bomRows"], [{"id": 1}])
            self.assertEqual(legacy_item["bomCombinationRows"], [{"id": 2}])
            bom.assert_called_once()

        self.assertEqual(legacy_item["parameterRows"], item["parameterRows"])
        self.assertEqual([row["id"] for row in item["parameterRows"]], ["SP-DETAIL", "PP-DETAIL"])
        self.assertEqual(legacy_item["related"], item["related"])
        self.assertEqual(
            [(row["id"], row["productIds"]) for row in item["related"]["certificates"]],
            [("CERT-DETAIL", [other.pk, product.pk])],
        )

    def test_product_detail_get_does_not_generate_thumbnail_synchronously(self):
        self.set_domains("Domain A")
        views.upsert_product({
            "kingdeeCode": "P-FAST-DETAIL",
            "name": "Fast detail product",
            "productDomain": "Domain A",
            "imageData": "/files/product_archive/product_images/detail.png",
        })
        detail_product_id = self.product_pk("P-FAST-DETAIL")

        with patch("product_archive.views.ensure_product_thumbnail") as ensure_mock:
            response = views.product_detail(
                self.get_request(f"/api/product-archive/products/{detail_product_id}/"),
                detail_product_id,
            )

        self.assertEqual(response.status_code, 200)
        ensure_mock.assert_not_called()
        payload = self.response_json(response)
        self.assertEqual(payload["item"]["id"], detail_product_id)
        self.assertEqual(
            urlsplit(payload["item"]["imageData"]).path,
            "/files/product_archive/product_images/detail.png",
        )

    def test_product_image_variants_are_jpeg_and_enforce_each_slot_limit(self):
        admin = self.create_admin()
        self.set_domains("Domain A")
        image_size = (1400, 1000)
        image_bytes = os.urandom(image_size[0] * image_size[1] * 3)
        with TemporaryDirectory() as temp_dir, override_settings(BASE_DIR=Path(temp_dir)):
            image_dir = Path(temp_dir) / "files" / "product_archive" / "product_images"
            image_dir.mkdir(parents=True)
            for name in ("cover.png", "size.png", "detail.png", "other.png"):
                Image.frombytes("RGB", image_size, image_bytes).save(image_dir / name, format="PNG")
            product = views.upsert_product({
                "kingdeeCode": "P-IMAGE-VARIANTS",
                "name": "Image variants",
                "productDomain": "Domain A",
                "imageData": "/files/product_archive/product_images/cover.png",
                "sizeImage": "/files/product_archive/product_images/size.png",
                "detailImages": ["/files/product_archive/product_images/detail.png"],
                "otherImages": ["/files/product_archive/product_images/other.png"],
            })

            cases = (
                ("cover", 500 * 1024),
                ("size", 200 * 1024),
                ("detail-1", 200 * 1024),
                ("other-1", 100 * 1024),
            )
            for slot, max_bytes in cases:
                response = views.product_image_variant(self.get_request(
                    f"/api/product-archive/products/{product.pk}/image/?slot={slot}&variant=thumbnail",
                    admin.user_id,
                ), product.pk)
                with self.subTest(slot=slot):
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response["Content-Type"], "image/jpeg")
                    self.assertEqual(response["X-Content-Type-Options"], "nosniff")
                    self.assertLessEqual(len(response.content), max_bytes)
                    with Image.open(io.BytesIO(response.content)) as rendered:
                        self.assertEqual(rendered.format, "JPEG")

            preview = views.product_image_variant(self.get_request(
                f"/api/product-archive/products/{product.pk}/image/?slot=detail-1&variant=preview",
                admin.user_id,
            ), product.pk)
            self.assertEqual(preview.status_code, 200)
            self.assertLessEqual(len(preview.content), 1024 * 1024)

            with patch.object(
                views,
                "product_field_permissions_for_item",
                return_value={"imageData": "edit", "sizeImage": "hidden"},
            ):
                hidden_size = views.product_image_variant(self.get_request(
                    f"/api/product-archive/products/{product.pk}/image/?slot=size&variant=thumbnail",
                    admin.user_id,
                ), product.pk)
            self.assertEqual(hidden_size.status_code, 403)

            # A stale or corrupt cache file must not bypass the byte contract.
            cache_path = product_image_variant_path(product, "cover", "thumbnail")
            cache_path.write_bytes(b"x" * (500 * 1024 + 1))
            repaired = views.product_image_variant(self.get_request(
                f"/api/product-archive/products/{product.pk}/image/?slot=cover&variant=thumbnail",
                admin.user_id,
            ), product.pk)
            self.assertEqual(repaired.status_code, 200)
            self.assertLessEqual(len(repaired.content), 500 * 1024)

    def test_product_image_download_packages_selected_originals_with_expected_names(self):
        admin = self.create_admin()
        self.set_domains("Domain A")
        with TemporaryDirectory() as temp_dir, override_settings(BASE_DIR=Path(temp_dir)):
            image_dir = Path(temp_dir) / "files" / "product_archive" / "product_images"
            image_dir.mkdir(parents=True)
            cover_buffer = io.BytesIO()
            other_buffer = io.BytesIO()
            Image.new("RGB", (8, 6), color=(24, 96, 168)).save(cover_buffer, format="PNG")
            Image.new("RGB", (8, 6), color=(168, 96, 24)).save(other_buffer, format="WEBP")
            cover_bytes = cover_buffer.getvalue()
            other_bytes = other_buffer.getvalue()
            (image_dir / "cover.png").write_bytes(cover_bytes)
            (image_dir / "other.webp").write_bytes(other_bytes)
            product = views.upsert_product({
                "kingdeeCode": "P-IMAGE-DOWNLOAD",
                "name": "多功能电子讲台",
                "shortName": "电子讲台",
                "model": "9.1.12.0160",
                "productDomain": "Domain A",
                "imageData": "/files/product_archive/product_images/cover.png",
                "otherImages": ["/files/product_archive/product_images/other.webp"],
            })

            response = views.product_images_download(self.json_request(
                "post",
                f"/api/product-archive/products/{product.pk}/images/download/",
                {"slots": ["other-1", "cover"]},
                admin.user_id,
            ), product.pk)

            self.assertEqual(response.status_code, 200)
            self.assertEqual(response["Content-Type"], "application/zip")
            self.assertEqual(response["X-Product-Image-Count"], "2")
            self.assertIn("filename*=UTF-8''", response["Content-Disposition"])
            archive_bytes = b"".join(response.streaming_content)
            close_response_resources(response)
            with zipfile.ZipFile(io.BytesIO(archive_bytes)) as package:
                names = package.namelist()
                self.assertEqual(names, [
                    "电子讲台_9.1.12.0160图片/电子讲台_图片1.png",
                    "电子讲台_9.1.12.0160图片/电子讲台_图片2.webp",
                ])
                self.assertEqual(package.read(names[0]), cover_bytes)
                self.assertEqual(package.read(names[1]), other_bytes)

            stale_response = views.product_images_download(self.json_request(
                "post",
                f"/api/product-archive/products/{product.pk}/images/download/",
                {"slots": ["detail-1"]},
                admin.user_id,
            ), product.pk)
            self.assertEqual(stale_response.status_code, 409)

            with patch.object(views, "product_field_permissions_for_item", return_value={"imageData": "hidden"}):
                denied_response = views.product_images_download(self.json_request(
                    "post",
                    f"/api/product-archive/products/{product.pk}/images/download/",
                    {"slots": ["cover"]},
                    admin.user_id,
                ), product.pk)
            self.assertEqual(denied_response.status_code, 403)

    def test_product_gallery_normalizes_slots_and_uses_image_permission(self):
        self.set_domains("Domain A")
        item = views.upsert_product({
            "kingdeeCode": "P-GALLERY",
            "name": "Gallery product",
            "productDomain": "Domain A",
            "imageData": "https://example.com/cover.png",
            "sizeImage": "https://example.com/size.png",
            "detailImages": [
                "https://example.com/detail-1.png",
                "",
                "https://example.com/detail-3.png",
                "https://example.com/detail-4.png",
                "https://example.com/detail-ignored.png",
            ],
            "otherImages": [
                "https://example.com/other-1.png",
                "https://example.com/other-1.png",
                "https://example.com/other-2.png",
            ],
        })

        unrestricted = views.product_to_dict(item)
        gallery_hidden = views.product_to_dict(item, field_permissions={"imageData": "hidden"})
        size_hidden = views.product_to_dict(item, field_permissions={"sizeImage": "hidden"})

        self.assertEqual(unrestricted["imageData"], "https://example.com/cover.png")
        self.assertEqual(unrestricted["sizeImage"], "https://example.com/size.png")
        self.assertEqual(
            unrestricted["sizeImageThumb"],
            f"/api/product-archive/products/{item.pk}/image/?slot=size&variant=thumbnail",
        )
        self.assertEqual(unrestricted["detailImages"], [
            "https://example.com/detail-1.png",
            "",
            "https://example.com/detail-3.png",
            "https://example.com/detail-4.png",
        ])
        self.assertEqual(unrestricted["otherImages"], [
            "https://example.com/other-1.png",
            "https://example.com/other-2.png",
        ])
        self.assertNotIn("imageData", gallery_hidden)
        self.assertNotIn("imageThumb", gallery_hidden)
        self.assertNotIn("detailImages", gallery_hidden)
        self.assertNotIn("otherImages", gallery_hidden)
        self.assertEqual(gallery_hidden["sizeImage"], "https://example.com/size.png")
        self.assertNotIn("sizeImage", size_hidden)
        self.assertNotIn("sizeImageThumb", size_hidden)
        self.assertNotIn("sizeImagePreview", size_hidden)
        self.assertEqual(size_hidden["imageData"], "https://example.com/cover.png")

    def test_product_gallery_is_preserved_when_image_field_is_readonly(self):
        self.set_domains("Domain A")
        item = views.upsert_product({
            "kingdeeCode": "P-GALLERY-READONLY",
            "name": "Readonly gallery",
            "productDomain": "Domain A",
            "imageData": "https://example.com/cover-original.png",
            "sizeImage": "https://example.com/size-original.png",
            "detailImages": ["https://example.com/detail-original.png"],
            "otherImages": ["https://example.com/other-original.png"],
        })
        submitted = {
            **views.unfiltered_product_payload(item),
            "imageData": "https://example.com/cover-forged.png",
            "sizeImage": "https://example.com/size-forged.png",
            "detailImages": ["https://example.com/detail-forged.png"],
            "otherImages": ["https://example.com/other-forged.png"],
        }

        preserved = views.preserve_non_editable_product_fields(
            item,
            submitted,
            {"imageData": "readonly", "sizeImage": "readonly"},
        )

        self.assertEqual(preserved["imageData"], "https://example.com/cover-original.png")
        self.assertEqual(preserved["sizeImage"], "https://example.com/size-original.png")
        self.assertEqual(preserved["detailImages"][0], "https://example.com/detail-original.png")
        self.assertEqual(preserved["otherImages"], ["https://example.com/other-original.png"])

    def test_shared_parameter_rename_remaps_all_product_copies(self):
        admin = self.create_admin()
        views.upsert_product({
            "kingdeeCode": "P-SHARED",
            "name": "Product",
            "productDomain": "Domain A",
        })
        shared_product_id = self.product_pk("P-SHARED")
        shared_product = ProductArchiveProduct.objects.get(pk=shared_product_id)
        shared_product.payload = {"parameterOrder": [f"SP-OLD__{shared_product_id}"]}
        shared_product.save(update_fields=["payload", "updated_at"])
        views.upsert_parameter({
            "id": "SP-OLD",
            "bid": "Old bid",
            "tender": "Old tender",
            "scheme": "Old scheme",
        })
        views.upsert_product_parameter({
            "id": f"SP-OLD__{shared_product_id}",
            "productId": shared_product_id,
            "sourceParameterId": "SP-OLD",
            "bid": "Old bid",
            "tender": "Old tender",
            "scheme": "Old scheme",
        })

        response = views.parameter_detail(
            self.json_request(
                "put",
                "/api/product-archive/parameters/SP-OLD/",
                {
                    "id": "SP-NEW",
                    "bid": "New bid",
                    "tender": "New tender",
                    "scheme": "New scheme",
                },
                admin.user_id,
            ),
            "SP-OLD",
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(ProductArchiveParameter.objects.filter(code="SP-OLD").exists())
        self.assertTrue(ProductArchiveParameter.objects.filter(code="SP-NEW").exists())
        self.assertFalse(ProductArchiveProductParameter.objects.filter(source_parameter_id="SP-OLD").exists())
        copies = list(ProductArchiveProductParameter.objects.filter(
            source_parameter_id="SP-NEW",
            product_id=shared_product_id,
            deleted_at__isnull=True,
        ))
        self.assertEqual(len(copies), 1)
        copy = copies[0]
        self.assertEqual(copy.payload.get("sourceParameterId"), "SP-NEW")
        self.assertEqual((copy.bid, copy.tender, copy.scheme), ("New bid", "New tender", "New scheme"))
        product = ProductArchiveProduct.objects.get(kingdee_code="P-SHARED")
        self.assertIn(copy.code, product.payload.get("parameterOrder", []))

    def test_shared_product_parameter_copy_can_be_renamed_without_losing_order_or_history(self):
        admin = self.create_admin()
        views.upsert_product({
            "kingdeeCode": "P-COPY-RENAME",
            "name": "Product",
            "productDomain": "Domain A",
            "parameterOrder": ["PP-COPY-OLD", "PP-COPY-OTHER"],
        })
        rename_product_id = self.product_pk("P-COPY-RENAME")
        views.upsert_parameter({"id": "SP-COPY-RENAME", "bid": "Shared bid"})
        copy = views.upsert_product_parameter({
            "id": "PP-COPY-OLD",
            "productId": rename_product_id,
            "sourceParameterId": "SP-COPY-RENAME",
            "bid": "Before",
            "tender": "Tender before",
            "scheme": "Scheme before",
        })
        views.upsert_product_parameter({
            "id": "PP-COPY-OTHER",
            "productId": rename_product_id,
            "bid": "Other",
        })
        previous_history = views.upsert_history({
            "id": "H-COPY-OLD",
            "targetType": "parameter",
            "targetId": copy.code,
            "action": "已有历史",
        })

        response = views.product_parameter_detail(
            self.json_request(
                "patch",
                "/api/product-archive/product-parameters/PP-COPY-OLD/",
                {"id": "PP-COPY-NEW", "bid": "After"},
                admin.user_id,
            ),
            "PP-COPY-OLD",
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(ProductArchiveProductParameter.objects.filter(code="PP-COPY-OLD").exists())
        renamed = ProductArchiveProductParameter.objects.get(code="PP-COPY-NEW")
        self.assertEqual(renamed.pk, copy.pk)
        self.assertEqual(renamed.product_id, rename_product_id)
        self.assertEqual(renamed.source_parameter_id, "SP-COPY-RENAME")
        self.assertEqual(renamed.payload.get("sourceParameterId"), "SP-COPY-RENAME")
        product = ProductArchiveProduct.objects.get(kingdee_code="P-COPY-RENAME")
        self.assertEqual(product.payload.get("parameterOrder"), ["PP-COPY-NEW", "PP-COPY-OTHER"])
        previous_history.refresh_from_db()
        self.assertEqual(previous_history.target_id, "PP-COPY-NEW")
        self.assertEqual(previous_history.payload.get("targetId"), "PP-COPY-NEW")
        self.assertTrue(ProductArchiveHistory.objects.filter(
            target_type="parameter",
            target_id="PP-COPY-NEW",
            action="编辑产品参数",
        ).exists())

    def test_shared_product_parameter_rename_rolls_back_on_binding_conflict(self):
        admin = self.create_admin()
        views.upsert_product({"kingdeeCode": "P-COPY-SOURCE", "name": "Source", "productDomain": "Domain A"})
        views.upsert_product({"kingdeeCode": "P-COPY-TARGET", "name": "Target", "productDomain": "Domain A"})
        source_product_id = self.product_pk("P-COPY-SOURCE")
        target_product_id = self.product_pk("P-COPY-TARGET")
        views.upsert_parameter({"id": "SP-COPY-CONFLICT", "bid": "Shared bid"})
        original = views.upsert_product_parameter({
            "id": "PP-COPY-CONFLICT-OLD",
            "productId": source_product_id,
            "sourceParameterId": "SP-COPY-CONFLICT",
            "bid": "Original",
            "tender": "Original tender",
            "scheme": "Original scheme",
        })
        views.upsert_product_parameter({
            "id": "PP-COPY-CONFLICT-EXISTING",
            "productId": target_product_id,
            "sourceParameterId": "SP-COPY-CONFLICT",
            "bid": "Existing",
            "tender": "Existing tender",
            "scheme": "Existing scheme",
        })
        source_product = ProductArchiveProduct.objects.get(kingdee_code="P-COPY-SOURCE")
        source_product.payload = {**source_product.payload, "parameterOrder": [original.code]}
        source_product.save(update_fields=["payload", "updated_at"])
        previous_history = views.upsert_history({
            "id": "H-COPY-CONFLICT",
            "targetType": "parameter",
            "targetId": original.code,
            "action": "已有历史",
        })

        response = views.product_parameter_detail(
            self.json_request(
                "patch",
                f"/api/product-archive/product-parameters/{original.code}/",
                {
                    "id": "PP-COPY-CONFLICT-NEW",
                    "productId": target_product_id,
                    "productIds": [target_product_id],
                },
                admin.user_id,
            ),
            original.code,
        )

        self.assertEqual(response.status_code, 409)
        rolled_back = ProductArchiveProductParameter.objects.get(pk=original.pk)
        self.assertEqual(rolled_back.code, "PP-COPY-CONFLICT-OLD")
        self.assertEqual(rolled_back.product_id, source_product_id)
        self.assertFalse(ProductArchiveProductParameter.objects.filter(code="PP-COPY-CONFLICT-NEW").exists())
        source_product.refresh_from_db()
        self.assertEqual(source_product.payload.get("parameterOrder"), ["PP-COPY-CONFLICT-OLD"])
        previous_history.refresh_from_db()
        self.assertEqual(previous_history.target_id, "PP-COPY-CONFLICT-OLD")

    def test_shared_parameter_restore_restores_copies_and_product_binding(self):
        admin = self.create_admin()
        views.upsert_product({
            "kingdeeCode": "P-RESTORE",
            "name": "Product",
            "productDomain": "Domain A",
        })
        restore_product_id = self.product_pk("P-RESTORE")
        restore_product = ProductArchiveProduct.objects.get(pk=restore_product_id)
        restore_product.payload = {"parameterOrder": [f"SP-RESTORE__{restore_product_id}"]}
        restore_product.save(update_fields=["payload", "updated_at"])
        views.upsert_parameter({
            "id": "SP-RESTORE",
            "bid": "Shared bid",
            "tender": "Shared tender",
            "scheme": "Shared scheme",
        })
        views.upsert_product_parameter({
            "id": f"SP-RESTORE__{restore_product_id}",
            "productId": restore_product_id,
            "sourceParameterId": "SP-RESTORE",
            "bid": "Shared bid",
            "tender": "Shared tender",
            "scheme": "Shared scheme",
        })

        delete_response = views.parameter_detail(
            self.delete_request(
                "/api/product-archive/parameters/SP-RESTORE/",
                admin.user_id,
            ),
            "SP-RESTORE",
        )
        restore_response = views.parameter_detail(
            self.json_request(
                "post",
                "/api/product-archive/parameters/SP-RESTORE/",
                {"restore": True},
                admin.user_id,
            ),
            "SP-RESTORE",
        )

        self.assertEqual(delete_response.status_code, 200)
        self.assertEqual(restore_response.status_code, 200)
        master = ProductArchiveParameter.objects.get(code="SP-RESTORE")
        self.assertIsNone(master.deleted_at)
        copies = list(ProductArchiveProductParameter.objects.filter(
            source_parameter_id="SP-RESTORE",
            product_id=restore_product_id,
            deleted_at__isnull=True,
        ))
        self.assertEqual(len(copies), 1)
        copy = copies[0]
        self.assertEqual(copy.payload.get("sourceParameterId"), "SP-RESTORE")
        product = ProductArchiveProduct.objects.get(kingdee_code="P-RESTORE")
        self.assertIn(copy.code, product.payload.get("parameterOrder", []))
        self.assertIn(restore_product_id, self.response_json(restore_response)["item"]["productIds"])

    def test_unsigned_anonymous_file_download_is_denied_but_signed_link_works(self):
        relative_path = "product_images/20260718/private.png"
        with TemporaryDirectory() as temp_dir:
            with override_settings(BASE_DIR=Path(temp_dir)):
                disk_path = Path(temp_dir) / "files" / "product_archive" / relative_path
                disk_path.parent.mkdir(parents=True, exist_ok=True)
                disk_path.write_bytes(b"\x89PNG\r\n\x1a\n")

                unsigned_response = views.product_archive_file_download(
                    self.factory.get(f"/files/product_archive/{relative_path}"),
                    relative_path,
                )
                signed_url = signed_file_url(relative_path)
                parsed_signed_url = urlsplit(signed_url)
                self.assertTrue(parse_qs(parsed_signed_url.query).get("token"))
                signed_response = views.product_archive_file_download(
                    self.factory.get(signed_url),
                    relative_path,
                )
                try:
                    self.assertIn(unsigned_response.status_code, (401, 403))
                    self.assertEqual(signed_response.status_code, 200)
                finally:
                    close_response_resources(unsigned_response)
                    close_response_resources(signed_response)

    def test_upload_rejects_allowed_mime_and_extension_with_invalid_bytes(self):
        admin = self.create_admin()
        forged_image = SimpleUploadedFile(
            "forged.png",
            b"<html><script>alert(1)</script></html>",
            content_type="image/png",
        )
        forged_pdf = SimpleUploadedFile(
            "forged.pdf",
            b"PK\x03\x04this-is-a-zip-not-a-pdf",
            content_type="application/pdf",
        )
        mismatched_certificate = SimpleUploadedFile(
            "forged.png",
            b"%PDF-1.4\n",
            content_type="image/png",
        )

        with TemporaryDirectory() as temp_dir:
            with override_settings(BASE_DIR=Path(temp_dir)):
                image_request = self.factory.post(
                    "/api/product-archive/files/upload/",
                    {"kind": "product-image", "file": forged_image},
                )
                image_request.auth_user_id = admin.user_id
                image_request.auth_is_proxy = False
                pdf_request = self.factory.post(
                    "/api/product-archive/files/upload/",
                    {"kind": "certificate-attachment", "file": forged_pdf},
                )
                pdf_request.auth_user_id = admin.user_id
                pdf_request.auth_is_proxy = False
                mismatch_request = self.factory.post(
                    "/api/product-archive/files/upload/",
                    {"kind": "certificate-attachment", "file": mismatched_certificate},
                )
                mismatch_request.auth_user_id = admin.user_id
                mismatch_request.auth_is_proxy = False
                image_response = views.product_archive_file_upload(image_request)
                pdf_response = views.product_archive_file_upload(pdf_request)
                mismatch_response = views.product_archive_file_upload(mismatch_request)

        self.assertEqual(image_response.status_code, 400)
        self.assertEqual(pdf_response.status_code, 400)
        self.assertEqual(mismatch_response.status_code, 400)

    def test_size_image_upload_and_discard_use_independent_field_permission(self):
        admin = self.create_admin()
        image_buffer = io.BytesIO()
        Image.new("RGB", (40, 30), color=(48, 96, 144)).save(image_buffer, format="PNG")
        image_bytes = image_buffer.getvalue()
        permissions = {"imageData": "hidden", "sizeImage": "edit"}

        with TemporaryDirectory() as temp_dir, override_settings(BASE_DIR=Path(temp_dir)):
            size_upload = SimpleUploadedFile("size.png", image_bytes, content_type="image/png")
            size_request = self.factory.post(
                "/api/product-archive/files/upload/",
                {"kind": "product-image", "slot": "size", "file": size_upload},
            )
            size_request.auth_user_id = admin.user_id
            with patch.object(views, "effective_product_field_permissions", return_value=permissions):
                size_response = views.product_archive_file_upload(size_request)
            self.assertEqual(size_response.status_code, 201)
            uploaded = self.response_json(size_response)["item"]

            cover_upload = SimpleUploadedFile("cover.png", image_bytes, content_type="image/png")
            cover_request = self.factory.post(
                "/api/product-archive/files/upload/",
                {"kind": "product-image", "slot": "cover", "file": cover_upload},
            )
            cover_request.auth_user_id = admin.user_id
            with patch.object(views, "effective_product_field_permissions", return_value=permissions):
                cover_response = views.product_archive_file_upload(cover_request)
            self.assertEqual(cover_response.status_code, 403)

            discard_request = self.json_request(
                "post",
                "/api/product-archive/files/discard/",
                {"kind": "product-image", "slot": "size", "url": uploaded["url"]},
                admin.user_id,
            )
            with patch.object(views, "effective_product_field_permissions", return_value=permissions):
                discard_response = views.product_archive_file_discard(discard_request)
            self.assertEqual(discard_response.status_code, 200)

    def test_unsafe_and_ssrf_style_resource_urls_are_rejected(self):
        admin = self.create_admin()
        self.set_domains("Domain A")
        unsafe_urls = (
            "file:///etc/passwd",
            "javascript:alert(1)",
            "http://localhost/private",
            "http://127.0.0.1/private",
            "http://[::1]/private",
            "http://169.254.169.254/latest/meta-data/",
        )

        safe_response = views.products(self.json_request(
            "post",
            "/api/product-archive/products/",
            {
                "kingdeeCode": "P-SAFE-URL",
                "name": "Safe URL",
                "productDomain": "Domain A",
                "documentUrls": {"brochure": "https://example.com/brochure.pdf"},
            },
            admin.user_id,
        ))
        self.assertEqual(safe_response.status_code, 201)

        for index, unsafe_url in enumerate(unsafe_urls, start=1):
            response = views.products(self.json_request(
                "post",
                "/api/product-archive/products/",
                {
                    "kingdeeCode": f"P-UNSAFE-{index}",
                    "name": "Unsafe URL",
                    "productDomain": "Domain A",
                    "documentUrls": {"brochure": unsafe_url},
                },
                admin.user_id,
            ))
            with self.subTest(url=unsafe_url):
                self.assertEqual(response.status_code, 400)
                self.assertFalse(ProductArchiveProduct.objects.filter(kingdee_code=f"P-UNSAFE-{index}").exists())

        certificate_response = views.certificates(self.json_request(
            "post",
            "/api/product-archive/certificates/",
            {
                "id": "CERT-SSRF",
                "name": "Unsafe certificate",
                "type": "CCC证书",
                "previewUrl": "http://169.254.169.254/latest/meta-data/report.pdf",
                "previewFileName": "report.pdf",
                "previewFileType": "application/pdf",
            },
            admin.user_id,
        ))
        self.assertEqual(certificate_response.status_code, 400)

    def test_product_links_can_explicitly_be_marked_not_provided(self):
        admin = self.create_admin()
        self.set_domains("Domain A")
        response = views.products(self.json_request(
            "post",
            "/api/product-archive/products/",
            {
                "kingdeeCode": "P-NOT-PROVIDED-LINKS",
                "name": "Explicitly unavailable links",
                "productDomain": "Domain A",
                "documentUrls": {"brochure": views.PRODUCT_RESOURCE_NOT_PROVIDED},
                "priceInfo": {"bomLink": views.PRODUCT_RESOURCE_NOT_PROVIDED},
            },
            admin.user_id,
        ))

        self.assertEqual(response.status_code, 201)
        product_id = self.response_json(response)["item"]["id"]
        product = ProductArchiveProduct.objects.get(pk=product_id)
        self.assertEqual(
            product.payload["documentUrls"]["brochure"],
            views.PRODUCT_RESOURCE_NOT_PROVIDED,
        )
        self.assertEqual(
            product.payload["priceInfo"]["bomLink"],
            views.PRODUCT_RESOURCE_NOT_PROVIDED,
        )

    def test_shared_parameter_binding_batch_is_atomic(self):
        admin = self.create_admin()
        self.set_domains("Domain A")
        views.upsert_product({"kingdeeCode": "P-BATCH-1", "name": "One", "productDomain": "Domain A"})
        views.upsert_product({"kingdeeCode": "P-BATCH-2", "name": "Two", "productDomain": "Domain A"})
        batch_one_id = self.product_pk("P-BATCH-1")
        batch_two_id = self.product_pk("P-BATCH-2")
        parameter = {
            "id": "SP-BATCH",
            "bid": "Bid v1",
            "tender": "Tender v1",
            "scheme": "Scheme v1",
            "scope": "shared",
        }

        rejected = views.shared_parameter_bindings(self.json_request(
            "post",
            "/api/product-archive/parameter-bindings/",
            {"parameter": parameter, "productIds": [batch_one_id, "MISSING"]},
            admin.user_id,
        ))
        self.assertEqual(rejected.status_code, 400)
        self.assertFalse(ProductArchiveParameter.objects.filter(code="SP-BATCH").exists())
        self.assertFalse(ProductArchiveProductParameter.objects.filter(source_parameter_id="SP-BATCH").exists())

        created = views.shared_parameter_bindings(self.json_request(
            "post",
            "/api/product-archive/parameter-bindings/",
            {"parameter": parameter, "productIds": [batch_one_id, batch_two_id]},
            admin.user_id,
        ))
        self.assertEqual(created.status_code, 201)
        copies = list(ProductArchiveProductParameter.objects.filter(
            source_parameter_id="SP-BATCH",
            deleted_at__isnull=True,
        ))
        self.assertEqual({copy.product_id for copy in copies}, {batch_one_id, batch_two_id})
        for copy in copies:
            product = ProductArchiveProduct.objects.get(pk=copy.product_id)
            self.assertIn(copy.code, product.payload.get("parameterOrder", []))

        updated_parameter = {**parameter, "bid": "Bid v2"}
        updated = views.shared_parameter_bindings(self.json_request(
            "post",
            "/api/product-archive/parameter-bindings/",
            {
                "originalId": "SP-BATCH",
                "parameter": updated_parameter,
                "productIds": [batch_two_id],
            },
            admin.user_id,
        ))
        self.assertEqual(updated.status_code, 200)
        active_copies = list(ProductArchiveProductParameter.objects.filter(
            source_parameter_id="SP-BATCH",
            deleted_at__isnull=True,
        ))
        self.assertEqual([(copy.product_id, copy.bid) for copy in active_copies], [(batch_two_id, "Bid v2")])
        removed_copy = ProductArchiveProductParameter.objects.get(
            source_parameter_id="SP-BATCH",
            product_id=batch_one_id,
        )
        self.assertIsNotNone(removed_copy.deleted_at)
        first_product = ProductArchiveProduct.objects.get(kingdee_code="P-BATCH-1")
        self.assertNotIn(removed_copy.code, first_product.payload.get("parameterOrder", []))

    def test_shared_parameter_binding_ignores_soft_deleted_product_copies_for_revisions(self):
        self.set_domains("Domain A")
        products = {}
        for suffix in ("ACTIVE", "HISTORICAL", "NEW"):
            products[suffix] = views.upsert_product({
                "kingdeeCode": f"P-SHARED-{suffix}",
                "name": f"Shared {suffix.lower()}",
                "productDomain": "Domain A",
            })
        parameter = views.upsert_parameter({
            "id": "SP-SOFT-DELETED-COPY",
            "bid": "Bid v1",
            "tender": "Tender v1",
            "scheme": "Scheme v1",
            "scope": "shared",
        })
        views.upsert_product_parameter({
            "id": "PP-SHARED-ACTIVE",
            "sourceParameterId": parameter.code,
            "productId": products["ACTIVE"].pk,
            "bid": parameter.bid,
            "tender": parameter.tender,
            "scheme": parameter.scheme,
        })
        historical_copy = views.upsert_product_parameter({
            "id": "PP-SHARED-HISTORICAL",
            "sourceParameterId": parameter.code,
            "productId": products["HISTORICAL"].pk,
            "bid": parameter.bid,
            "tender": parameter.tender,
            "scheme": parameter.scheme,
        })
        historical_copy.deleted_at = timezone.now()
        historical_copy.save(update_fields=["deleted_at", "updated_at"])

        payload = {
            "originalId": parameter.code,
            "parameter": {
                **views.parameter_to_dict(parameter),
                "scheme": "Scheme v2",
            },
            "productIds": [products["ACTIVE"].pk, products["NEW"].pk],
            "productRevisions": {
                str(products["ACTIVE"].pk): views.item_revision(products["ACTIVE"]),
                str(products["NEW"].pk): views.item_revision(products["NEW"]),
            },
        }
        request = self.factory.post(
            "/api/product-archive/parameter-bindings/",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            content_type="application/json",
        )

        response = views.shared_parameter_bindings(request)

        self.assertEqual(response.status_code, 200)
        historical_copy.refresh_from_db()
        self.assertIsNotNone(historical_copy.deleted_at)
        self.assertEqual(
            set(ProductArchiveProductParameter.objects.filter(
                source_parameter_id=parameter.code,
                deleted_at__isnull=True,
            ).values_list("product_id", flat=True)),
            {products["ACTIVE"].pk, products["NEW"].pk},
        )

    def test_product_parameter_and_certificate_batches_roll_back_together(self):
        admin = self.create_admin()
        self.set_domains("Domain A")
        views.upsert_product({"kingdeeCode": "P-BATCH", "name": "Batch", "productDomain": "Domain A"})
        batch_product_id = self.product_pk("P-BATCH")
        views.upsert_certificate({
            "id": "CERT-BATCH",
            "name": "Certificate",
            "type": "CCC证书",
            "previewUrl": "data:application/pdf;base64,JVBERi0x",
            "previewFileName": "certificate.pdf",
            "previewFileType": "application/pdf",
        })

        parameter_response = views.product_parameter_bindings(self.json_request(
            "post",
            "/api/product-archive/product-parameter-bindings/",
            {
                "productId": batch_product_id,
                "parameters": [
                    {"id": "PP-BATCH-OK", "bid": "One"},
                    {"id": "PP-BATCH-BAD", "sourceParameterId": "MISSING", "bid": "Two"},
                ],
                "parameterOrder": ["PP-BATCH-OK", "PP-BATCH-BAD"],
            },
            admin.user_id,
        ))
        self.assertEqual(parameter_response.status_code, 400)
        self.assertFalse(ProductArchiveProductParameter.objects.filter(code__startswith="PP-BATCH").exists())
        product = ProductArchiveProduct.objects.get(kingdee_code="P-BATCH")
        self.assertEqual(product.payload.get("parameterOrder", []), [])

        certificate_response = views.certificate_bindings(self.json_request(
            "post",
            "/api/product-archive/certificate-bindings/",
            {
                "productId": batch_product_id,
                "certificateIds": ["CERT-BATCH", "CERT-MISSING"],
                "bind": True,
            },
            admin.user_id,
        ))
        self.assertEqual(certificate_response.status_code, 400)
        certificate = ProductArchiveCertificate.objects.get(code="CERT-BATCH")
        self.assertEqual(certificate.product_ids, [])
        self.assertFalse(ProductArchiveHistory.objects.filter(
            target_type="product",
            target_id=str(batch_product_id),
        ).exists())

    def test_stale_revision_and_oversized_identifiers_are_rejected(self):
        admin = self.create_admin()
        self.set_domains("Domain A")
        product = views.upsert_product({
            "kingdeeCode": "P-REVISION",
            "name": "Before",
            "productDomain": "Domain A",
        })
        original = views.product_to_dict(product)

        first = views.product_detail(
            self.json_request(
                "patch",
                f"/api/product-archive/products/{product.pk}/",
                {"revision": original["revision"], "name": "First"},
                admin.user_id,
            ),
            product.pk,
        )
        stale = views.product_detail(
            self.json_request(
                "patch",
                f"/api/product-archive/products/{product.pk}/",
                {"revision": original["revision"], "name": "Stale"},
                admin.user_id,
            ),
            product.pk,
        )
        self.assertEqual(first.status_code, 200)
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(ProductArchiveProduct.objects.get(kingdee_code="P-REVISION").name, "First")

        oversized = views.parameters(self.json_request(
            "post",
            "/api/product-archive/parameters/",
            {"id": "X" * 129, "bid": "value"},
            admin.user_id,
        ))
        self.assertEqual(oversized.status_code, 400)

    def test_sensitive_word_lengths_are_rejected_before_database_write(self):
        admin = self.create_admin()
        for word, expected_message in (
            ("X" * 256, "敏感词不能超过255个字符"),
            ("ß" * 128, "敏感词规范化结果不能超过255个字符"),
        ):
            with self.subTest(expected_message=expected_message):
                response = views.sensitive_words(self.json_request(
                    "post",
                    "/api/product-archive/sensitive-words/",
                    {"word": word},
                    admin.user_id,
                ))
                self.assertEqual(response.status_code, 400)
                self.assertEqual(self.response_json(response)["message"], expected_message)
        self.assertFalse(ProductArchiveSensitiveWord.objects.exists())

    def test_permission_char_fields_are_rejected_before_database_write(self):
        admin = self.create_admin()
        valid_group = {
            "name": views.PRODUCT_ARCHIVE_SYSTEM_ADMIN_GROUP_NAME,
            "enabled": True,
            "scopes": {},
            "fieldPermissions": {},
        }
        invalid_fields = (
            ({"key": "customFields.valid", "label": "L" * 129, "type": "text"}, "自定义字段名称不能超过128个字符"),
            ({"key": f"customFields.{'K' * 116}", "label": "Valid", "type": "text"}, "自定义字段标识不能超过128个字符"),
            ({"key": "customFields.valid", "label": "Valid", "type": "T" * 33}, "自定义字段类型不能超过32个字符"),
        )
        for field, expected_message in invalid_fields:
            with self.subTest(expected_message=expected_message):
                response = views.product_field_permissions(self.json_request(
                    "put",
                    "/api/product-archive/product-field-permissions/",
                    {"fields": [field], "groups": [valid_group]},
                    admin.user_id,
                ))
                self.assertEqual(response.status_code, 400)
                self.assertEqual(self.response_json(response)["message"], expected_message)

        group_response = views.product_field_permissions(self.json_request(
            "put",
            "/api/product-archive/product-field-permissions/",
            {"fields": [], "groups": [{**valid_group, "name": "G" * 129}]},
            admin.user_id,
        ))
        self.assertEqual(group_response.status_code, 400)
        self.assertEqual(self.response_json(group_response)["message"], "权限组名称不能超过128个字符")
        self.assertFalse(ProductArchiveFieldDefinition.objects.exists())
        self.assertTrue(ProductArchiveFieldPermissionGroup.objects.filter(
            name=views.PRODUCT_ARCHIVE_SYSTEM_ADMIN_GROUP_NAME,
        ).exists())

    def test_permission_groups_and_sort_orders_are_strictly_validated(self):
        admin = self.create_admin()
        valid_group = {
            "name": views.PRODUCT_ARCHIVE_SYSTEM_ADMIN_GROUP_NAME,
            "enabled": True,
            "scopes": {},
            "fieldPermissions": {},
        }

        non_object_response = views.product_field_permissions(self.json_request(
            "put",
            "/api/product-archive/product-field-permissions/",
            {"fields": [], "groups": [None]},
            admin.user_id,
        ))
        self.assertEqual(non_object_response.status_code, 400)
        self.assertEqual(
            self.response_json(non_object_response)["message"],
            "groups 数组中的每一项都必须是对象",
        )
        self.assertEqual(ProductArchiveFieldPermissionGroup.objects.count(), 1)

        invalid_values = (-1, 2147483648, 1.5, True)
        for sort_order in invalid_values:
            with self.subTest(target="field", sort_order=sort_order):
                response = views.product_field_permissions(self.json_request(
                    "put",
                    "/api/product-archive/product-field-permissions/",
                    {
                        "fields": [{
                            "key": "customFields.sort_test",
                            "label": "Sort test",
                            "type": "text",
                            "sortOrder": sort_order,
                        }],
                        "groups": [valid_group],
                    },
                    admin.user_id,
                ))
                self.assertEqual(response.status_code, 400)
                self.assertFalse(ProductArchiveFieldDefinition.objects.exists())

            with self.subTest(target="group", sort_order=sort_order):
                response = views.product_field_permissions(self.json_request(
                    "put",
                    "/api/product-archive/product-field-permissions/",
                    {
                        "fields": [],
                        "groups": [{**valid_group, "sortOrder": sort_order}],
                    },
                    admin.user_id,
                ))
                self.assertEqual(response.status_code, 400)
                saved_group = ProductArchiveFieldPermissionGroup.objects.get(
                    name=views.PRODUCT_ARCHIVE_SYSTEM_ADMIN_GROUP_NAME,
                )
                self.assertEqual(saved_group.sort_order, 0)

        maximum_response = views.product_field_permissions(self.json_request(
            "put",
            "/api/product-archive/product-field-permissions/",
            {
                "fields": [{
                    "key": "customFields.sort_test",
                    "label": "Sort test",
                    "type": "text",
                    "sortOrder": 2147483647,
                }],
                "groups": [{**valid_group, "sortOrder": 2147483647}],
            },
            admin.user_id,
        ))
        self.assertEqual(maximum_response.status_code, 200)
        self.assertEqual(
            ProductArchiveFieldDefinition.objects.get(key="customFields.sort_test").sort_order,
            2147483647,
        )
        self.assertEqual(
            ProductArchiveFieldPermissionGroup.objects.get(
                name=views.PRODUCT_ARCHIVE_SYSTEM_ADMIN_GROUP_NAME,
            ).sort_order,
            0,
        )

    def test_category_char_fields_return_400_and_roll_back(self):
        admin = self.create_admin()
        original_items = self.set_domains("Domain A")
        views.upsert_product({
            "kingdeeCode": "P-CATEGORY-LENGTH",
            "name": "Category length",
            "productDomain": "Domain A",
        })

        oversized_tree = [{"id": "DOMAIN-1", "name": "D" * 129, "children": []}]
        tree_response = views.categories(self.json_request(
            "put",
            "/api/product-archive/categories/",
            {"items": oversized_tree},
            admin.user_id,
        ))
        self.assertEqual(tree_response.status_code, 400)
        self.assertEqual(self.response_json(tree_response)["message"], "一级分类名称不能超过128个字符")

        update_response = views.categories(self.json_request(
            "put",
            "/api/product-archive/categories/",
            {
                "items": original_items,
                "productUpdates": [{
                    "kingdeeCode": "P-CATEGORY-LENGTH",
                    "productDomain": "Domain A",
                    "levelTwo": "L" * 129,
                }],
            },
            admin.user_id,
        ))
        self.assertEqual(update_response.status_code, 400)
        self.assertEqual(self.response_json(update_response)["message"], "二级分类不能超过128个字符")

        replace_response = views.replace_all(self.json_request(
            "post",
            "/api/product-archive/replace-all/",
            {
                "products": [],
                "parameters": [],
                "certificates": [],
                "categories": oversized_tree,
            },
            admin.user_id,
        ))
        self.assertEqual(replace_response.status_code, 400)
        self.assertEqual(ProductArchiveCategoryTree.objects.get(key="default").items, original_items)
        product = ProductArchiveProduct.objects.get(kingdee_code="P-CATEGORY-LENGTH")
        self.assertEqual((product.product_domain, product.level_two), ("Domain A", ""))

    def test_history_char_fields_are_bounded(self):
        valid_payload = {
            "id": "H-LENGTH",
            "targetType": "product",
            "targetId": "P-LENGTH",
            "time": "2026-07-18 00:00:00",
            "action": "Edit",
            "operator": "Admin",
        }
        cases = (
            ("id", 129, "历史记录编号不能超过128个字符"),
            ("targetType", 65, "历史目标类型不能超过64个字符"),
            ("targetId", 129, "历史目标编号不能超过128个字符"),
            ("time", 65, "历史时间不能超过64个字符"),
            ("action", 256, "历史操作不能超过255个字符"),
            ("operator", 129, "历史操作人不能超过128个字符"),
        )
        for field, length, expected_message in cases:
            with self.subTest(field=field):
                with self.assertRaisesMessage(ValueError, expected_message):
                    views.upsert_history({**valid_payload, field: "X" * length})
        self.assertFalse(ProductArchiveHistory.objects.exists())

        admin = self.create_admin(user_id="U-LONG-ACTOR", name="A" * 129)
        request = self.json_request("post", "/api/product-archive/products/", {}, admin.user_id)
        request.auth_actor_name = admin.name
        history = views.record_archive_history(
            request,
            "product",
            "P-LENGTH",
            "Edit",
        )
        self.assertEqual(history.operator, admin.user_id)
        self.assertEqual(history.payload["actorName"], admin.name)

    def test_uncommitted_upload_can_be_discarded_but_referenced_file_cannot(self):
        admin = self.create_admin()
        self.set_domains("Domain A")
        png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
        with TemporaryDirectory() as temp_dir:
            with override_settings(BASE_DIR=Path(temp_dir)):
                upload = SimpleUploadedFile("image.png", png, content_type="image/png")
                upload_request = self.factory.post(
                    "/api/product-archive/files/upload/",
                    {"kind": "product-image", "file": upload},
                )
                upload_request.auth_user_id = admin.user_id
                upload_response = views.product_archive_file_upload(upload_request)
                self.assertEqual(upload_response.status_code, 201)
                uploaded = self.response_json(upload_response)["item"]
                disk_path = Path(temp_dir) / "files" / uploaded["path"]
                self.assertTrue(disk_path.exists())

                discard = views.product_archive_file_discard(self.json_request(
                    "post",
                    "/api/product-archive/files/discard/",
                    {"kind": "product-image", "url": uploaded["url"]},
                    admin.user_id,
                ))
                self.assertEqual(discard.status_code, 200)
                self.assertFalse(disk_path.exists())

                second_upload = SimpleUploadedFile("image.png", png, content_type="image/png")
                second_request = self.factory.post(
                    "/api/product-archive/files/upload/",
                    {"kind": "product-image", "file": second_upload},
                )
                second_request.auth_user_id = admin.user_id
                second_item = self.response_json(views.product_archive_file_upload(second_request))["item"]
                views.upsert_product({
                    "kingdeeCode": "P-FILE-REF",
                    "name": "Referenced",
                    "productDomain": "Domain A",
                    "imageData": second_item["url"],
                })
                referenced_discard = views.product_archive_file_discard(self.json_request(
                    "post",
                    "/api/product-archive/files/discard/",
                    {"kind": "product-image", "url": second_item["url"]},
                    admin.user_id,
                ))
                self.assertEqual(referenced_discard.status_code, 409)

    def test_collection_search_and_pagination_are_bounded(self):
        admin = self.create_admin()
        self.set_domains("Domain A")
        for index in range(3):
            views.upsert_product({
                "kingdeeCode": f"P-PAGE-{index}",
                "name": f"Page product {index}",
                "productDomain": "Domain A",
            })
        response = views.products(self.get_request(
            "/api/product-archive/products/?q=Page&page=2&pageSize=2",
            admin.user_id,
        ))
        data = self.response_json(response)
        self.assertEqual(response.status_code, 200)
        self.assertEqual((data["page"], data["pageSize"], data["total"], data["totalPages"]), (2, 2, 3, 2))
        self.assertEqual([item["id"] for item in data["items"]], [self.product_pk("P-PAGE-2")])
        self.assertFalse(ProductArchiveCertificate.objects.filter(code="CERT-SSRF").exists())

    def test_shared_parameter_relationship_history_is_complete_and_not_duplicated(self):
        admin = self.create_admin()
        self.set_domains("Domain A")
        history_product_ids = {}
        for product_code in ("P-HISTORY-1", "P-HISTORY-2"):
            views.upsert_product({
                "kingdeeCode": product_code,
                "name": product_code,
                "productDomain": "Domain A",
            })
            history_product_ids[product_code] = self.product_pk(product_code)

        created = views.shared_parameter_bindings(self.json_request(
            "post",
            "/api/product-archive/parameter-bindings/",
            {
                "parameter": {
                    "id": "SP-HISTORY",
                    "bid": "Bid v1",
                    "tender": "Tender v1",
                    "scheme": "Scheme v1",
                    "scope": "shared",
                },
                "productIds": [history_product_ids["P-HISTORY-1"], history_product_ids["P-HISTORY-2"], history_product_ids["P-HISTORY-1"]],
            },
            admin.user_id,
        ))
        self.assertEqual(created.status_code, 201)
        self.assertEqual(
            sorted(ProductArchiveHistory.objects.filter(target_type="product").values_list("target_id", "action")),
            [(str(history_product_ids["P-HISTORY-1"]), "新增参数"), (str(history_product_ids["P-HISTORY-2"]), "新增参数")],
        )

        ProductArchiveHistory.objects.filter(target_type="product").delete()
        master = ProductArchiveParameter.objects.get(code="SP-HISTORY")
        updated = views.shared_parameter_bindings(self.json_request(
            "post",
            "/api/product-archive/parameter-bindings/",
            {
                "originalId": master.code,
                "parameter": {
                    **views.parameter_to_dict(master),
                    "bid": "Bid v2",
                },
                "productIds": [history_product_ids["P-HISTORY-2"]],
            },
            admin.user_id,
        ))
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(
            sorted(ProductArchiveHistory.objects.filter(target_type="product").values_list("target_id", "action")),
            [(str(history_product_ids["P-HISTORY-1"]), "取消绑定参数"), (str(history_product_ids["P-HISTORY-2"]), "更新参数")],
        )

        ProductArchiveHistory.objects.filter(target_type="product").delete()
        master = ProductArchiveParameter.objects.get(code="SP-HISTORY")
        deleted = views.parameter_detail(
            self.json_request(
                "delete",
                f"/api/product-archive/parameters/{master.code}/",
                {"revision": views.item_revision(master)},
                admin.user_id,
            ),
            master.code,
        )
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(
            list(ProductArchiveHistory.objects.filter(target_type="product").values_list("target_id", "action")),
            [(str(history_product_ids["P-HISTORY-2"]), "删除参数")],
        )

        ProductArchiveHistory.objects.filter(target_type="product").delete()
        master.refresh_from_db()
        restored = views.parameter_detail(
            self.json_request(
                "post",
                f"/api/product-archive/parameters/{master.code}/",
                {"restore": True, "revision": views.item_revision(master)},
                admin.user_id,
            ),
            master.code,
        )
        self.assertEqual(restored.status_code, 200)
        self.assertEqual(
            list(ProductArchiveHistory.objects.filter(target_type="product").values_list("target_id", "action")),
            [(str(history_product_ids["P-HISTORY-2"]), "恢复参数")],
        )

    def test_product_parameter_endpoints_record_relationship_history(self):
        admin = self.create_admin()
        self.set_domains("Domain A")
        views.upsert_product({"kingdeeCode": "P-PP-HISTORY", "name": "Product", "productDomain": "Domain A"})
        pp_history_product_id = self.product_pk("P-PP-HISTORY")

        created = views.product_parameters(self.json_request(
            "post",
            "/api/product-archive/product-parameters/",
            {
                "id": "PP-HISTORY",
                "productId": pp_history_product_id,
                "productIds": [pp_history_product_id],
                "bid": "Bid v1",
                "tender": "Tender v1",
                "scheme": "Scheme v1",
                "scope": "unique",
            },
            admin.user_id,
        ))
        self.assertEqual(created.status_code, 201)
        self.assertEqual(
            ProductArchiveHistory.objects.get(target_type="product", target_id=str(pp_history_product_id)).action,
            "新增参数",
        )

        ProductArchiveHistory.objects.filter(target_type="product").delete()
        parameter = ProductArchiveProductParameter.objects.get(code="PP-HISTORY")
        updated = views.product_parameter_detail(
            self.json_request(
                "patch",
                "/api/product-archive/product-parameters/PP-HISTORY/",
                {"revision": views.item_revision(parameter), "bid": "Bid v2"},
                admin.user_id,
            ),
            parameter.code,
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(
            ProductArchiveHistory.objects.get(target_type="product", target_id=str(pp_history_product_id)).action,
            "更新参数",
        )

        ProductArchiveHistory.objects.filter(target_type="product").delete()
        parameter.refresh_from_db()
        deleted = views.product_parameter_detail(
            self.json_request(
                "delete",
                "/api/product-archive/product-parameters/PP-HISTORY/",
                {"revision": views.item_revision(parameter)},
                admin.user_id,
            ),
            parameter.code,
        )
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(
            ProductArchiveHistory.objects.get(target_type="product", target_id=str(pp_history_product_id)).action,
            "删除参数",
        )

        ProductArchiveHistory.objects.filter(target_type="product").delete()
        parameter.refresh_from_db()
        restored = views.product_parameter_detail(
            self.json_request(
                "post",
                "/api/product-archive/product-parameters/PP-HISTORY/",
                {"restore": True, "revision": views.item_revision(parameter)},
                admin.user_id,
            ),
            parameter.code,
        )
        self.assertEqual(restored.status_code, 200)
        self.assertEqual(
            ProductArchiveHistory.objects.get(target_type="product", target_id=str(pp_history_product_id)).action,
            "恢复参数",
        )

        ProductArchiveHistory.objects.filter(target_type="product").delete()
        views.upsert_parameter({
            "id": "SP-PP-HISTORY",
            "bid": "Shared",
            "tender": "Shared tender",
            "scheme": "Shared scheme",
        })
        bound = views.product_parameter_bindings(self.json_request(
            "post",
            "/api/product-archive/product-parameter-bindings/",
            {
                "productId": pp_history_product_id,
                "parameters": [{
                    "id": "PP-SHARED-HISTORY",
                    "sourceParameterId": "SP-PP-HISTORY",
                    "bid": "Shared",
                    "tender": "Shared tender",
                    "scheme": "Shared scheme",
                    "scope": "shared",
                }],
            },
            admin.user_id,
        ))
        self.assertEqual(bound.status_code, 201)
        self.assertEqual(
            ProductArchiveHistory.objects.get(target_type="product", target_id=str(pp_history_product_id)).action,
            "绑定参数",
        )

        ProductArchiveHistory.objects.filter(target_type="product").delete()
        shared_copy = ProductArchiveProductParameter.objects.get(code="PP-SHARED-HISTORY")
        unbound = views.product_parameter_detail(
            self.json_request(
                "delete",
                "/api/product-archive/product-parameters/PP-SHARED-HISTORY/",
                {"revision": views.item_revision(shared_copy)},
                admin.user_id,
            ),
            shared_copy.code,
        )
        self.assertEqual(unbound.status_code, 200)
        self.assertEqual(
            ProductArchiveHistory.objects.get(
                target_type="product",
                target_id=str(pp_history_product_id),
            ).action,
            "取消绑定参数",
        )

    def test_certificate_relationship_history_is_complete_and_not_duplicated(self):
        admin = self.create_admin()
        self.set_domains("Domain A")
        cert_product_ids = {}
        for product_code in ("P-CERT-HISTORY-1", "P-CERT-HISTORY-2"):
            views.upsert_product({
                "kingdeeCode": product_code,
                "name": product_code,
                "productDomain": "Domain A",
            })
            cert_product_ids[product_code] = self.product_pk(product_code)
        certificate_payload = {
            "id": "CERT-HISTORY",
            "name": "Certificate v1",
            "type": "CCC证书",
            "productIds": [cert_product_ids["P-CERT-HISTORY-1"]],
            "ownerProductId": cert_product_ids["P-CERT-HISTORY-1"],
            "previewUrl": "data:application/pdf;base64,JVBERi0x",
            "previewFileName": "certificate.pdf",
            "previewFileType": "application/pdf",
        }

        created = views.certificates(self.json_request(
            "post",
            "/api/product-archive/certificates/",
            certificate_payload,
            admin.user_id,
        ))
        self.assertEqual(created.status_code, 201)
        self.assertEqual(
            list(ProductArchiveHistory.objects.filter(target_type="product").values_list("target_id", "action")),
            [(str(cert_product_ids["P-CERT-HISTORY-1"]), "新增证书材料")],
        )

        ProductArchiveHistory.objects.filter(target_type="product").delete()
        for _ in range(2):
            bound = views.certificate_bindings(self.json_request(
                "post",
                "/api/product-archive/certificate-bindings/",
                {
                    "productId": cert_product_ids["P-CERT-HISTORY-2"],
                    "certificateIds": ["CERT-HISTORY", "CERT-HISTORY"],
                    "bind": True,
                },
                admin.user_id,
            ))
            self.assertEqual(bound.status_code, 200)
        self.assertEqual(
            list(ProductArchiveHistory.objects.filter(target_type="product").values_list("target_id", "action")),
            [(str(cert_product_ids["P-CERT-HISTORY-2"]), "绑定证书材料")],
        )

        ProductArchiveHistory.objects.filter(target_type="product").delete()
        unbound = views.certificate_bindings(self.json_request(
            "post",
            "/api/product-archive/certificate-bindings/",
            {
                "productId": cert_product_ids["P-CERT-HISTORY-2"],
                "certificateIds": ["CERT-HISTORY"],
                "bind": False,
            },
            admin.user_id,
        ))
        self.assertEqual(unbound.status_code, 200)
        self.assertEqual(
            list(ProductArchiveHistory.objects.filter(target_type="product").values_list("target_id", "action")),
            [(str(cert_product_ids["P-CERT-HISTORY-2"]), "取消绑定证书材料")],
        )

        ProductArchiveHistory.objects.filter(target_type="product").delete()
        certificate = ProductArchiveCertificate.objects.get(code="CERT-HISTORY")
        updated = views.certificate_detail(
            self.json_request(
                "patch",
                "/api/product-archive/certificates/CERT-HISTORY/",
                {"revision": views.item_revision(certificate), "name": "Certificate v2"},
                admin.user_id,
            ),
            certificate.code,
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(
            list(ProductArchiveHistory.objects.filter(target_type="product").values_list("target_id", "action")),
            [(str(cert_product_ids["P-CERT-HISTORY-1"]), "更新证书材料")],
        )

        ProductArchiveHistory.objects.filter(target_type="product").delete()
        certificate.refresh_from_db()
        deleted = views.certificate_detail(
            self.json_request(
                "delete",
                "/api/product-archive/certificates/CERT-HISTORY/",
                {"revision": views.item_revision(certificate)},
                admin.user_id,
            ),
            certificate.code,
        )
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(
            list(ProductArchiveHistory.objects.filter(target_type="product").values_list("target_id", "action")),
            [(str(cert_product_ids["P-CERT-HISTORY-1"]), "删除证书材料")],
        )

        ProductArchiveHistory.objects.filter(target_type="product").delete()
        certificate.refresh_from_db()
        restored = views.certificate_detail(
            self.json_request(
                "post",
                "/api/product-archive/certificates/CERT-HISTORY/",
                {"restore": True, "revision": views.item_revision(certificate)},
                admin.user_id,
            ),
            certificate.code,
        )
        self.assertEqual(restored.status_code, 200)
        self.assertEqual(
            list(ProductArchiveHistory.objects.filter(target_type="product").values_list("target_id", "action")),
            [(str(cert_product_ids["P-CERT-HISTORY-1"]), "恢复证书材料")],
        )
