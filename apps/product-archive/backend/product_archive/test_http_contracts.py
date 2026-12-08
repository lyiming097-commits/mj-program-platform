import base64
import importlib
import io
import json
import os
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import urlsplit

from django.core.files.uploadedfile import SimpleUploadedFile
from django.apps import apps
from django.test import Client, RequestFactory, TestCase, override_settings
from django.utils import timezone
from PIL import Image

from product_identity.org_client import AuthOrgClientError

from . import views
from .file_access import signed_file_url
from .file_cleanup import cleanup_orphaned_archive_files
from .models import (
    ProductArchiveBomGroup,
    ProductArchiveBomPermission,
    ProductArchiveCategoryTree,
    ProductArchiveCertificate,
    ProductArchiveConfigurationRevision,
    ProductArchiveDomainFieldConfig,
    ProductArchiveFieldPermissionGroup,
    ProductArchiveHistory,
    ProductArchivePriceFactorDefault,
    ProductArchivePriceReviewPreference,
    ProductArchiveProductListPreference,
    ProductArchiveProduct,
    ProductArchiveProductParameter,
    ProductArchiveSensitiveWord,
)
from .test_support import AdminRequestFactory, set_business_identity


ADMIN_IDENTITY = {
    "ok": True,
    "userId": "U-HTTP-ADMIN",
    "name": "HTTP Admin",
    "actorUserId": "U-HTTP-ADMIN",
    "isProxying": False,
    "isSystemAdmin": True,
    "canUseSystemAdmin": True,
}


class ProductArchiveHttpContractTests(TestCase):
    def setUp(self):
        self.client = Client(HTTP_SEC_FETCH_SITE="same-origin")
        self.client.cookies["mj_auth_token"] = "test-token"
        self.introspection = patch(
            "product_identity.middleware.introspect_auth_token",
            return_value=ADMIN_IDENTITY,
        )
        self.org_snapshot = patch(
            "product_archive.views.get_auth_organization_snapshot",
            return_value=([], [], 1),
        )
        self.introspection_mock = self.introspection.start()
        self.org_snapshot_mock = self.org_snapshot.start()
        self.addCleanup(self.introspection.stop)
        self.addCleanup(self.org_snapshot.stop)
        ProductArchiveCategoryTree.objects.create(
            key="default",
            items=[{"id": "DOMAIN-A", "name": "Domain A", "children": []}],
        )

    def test_product_name_filter_can_exclude_short_names(self):
        named = ProductArchiveProduct.objects.create(name="Target product", product_domain="Domain A")
        abbreviated = ProductArchiveProduct.objects.create(
            name="Other product", short_name="Target abbreviation", product_domain="Domain A",
        )
        for query, expected in (
            ({"name": "Target"}, {named.pk, abbreviated.pk}),
            ({"name": "Target", "includeShortName": "0"}, {named.pk}),
            ({"q": "Target", "includeShortName": "0"}, {named.pk, abbreviated.pk}),
        ):
            with self.subTest(query=query):
                response = self.client.get("/api/product-archive/products/", query)
                self.assertEqual(response.status_code, 200, response.content)
                self.assertEqual({int(item["id"]) for item in response.json()["items"]}, expected)

    def test_product_parameter_filter_only_searches_selected_active_fields(self):
        products = {}
        for field in ("scheme", "tender", "bid", "note"):
            product = ProductArchiveProduct.objects.create(name=field, product_domain="Domain A")
            ProductArchiveProductParameter.objects.create(code=field, product=product, **{field: "Target"})
            products[field] = product.pk
        retired = ProductArchiveProduct.objects.create(name="Retired parameter", product_domain="Domain A")
        ProductArchiveProductParameter.objects.create(code="retired-live", product=retired, scheme="Other")
        ProductArchiveProductParameter.objects.create(
            code="retired", product=retired, scheme="Target", deleted_at=timezone.now(),
        )

        for query, expected in (
            ({}, set(products.values())),
            ({"parameterFields": "scheme, tender, bid"}, {products[key] for key in ("scheme", "tender", "bid")}),
            ({"parameterFields": "scheme,note,invalid"}, {products["scheme"]}),
            ({"parameterFields": ""}, set()),
            ({"parameterFields": "note,invalid"}, set()),
        ):
            with self.subTest(query=query):
                response = self.client.get("/api/product-archive/products/", {"parameter": "Target", **query})
                self.assertEqual(response.status_code, 200, response.content)
                self.assertEqual({int(item["id"]) for item in response.json()["items"]}, expected)

    def test_product_column_filters_respect_domain_field_permissions(self):
        self.introspection_mock.return_value = {
            **ADMIN_IDENTITY,
            "userId": "U-FILTER-READER",
            "actorUserId": "U-FILTER-READER",
            "isSystemAdmin": False,
            "canUseSystemAdmin": False,
        }
        group = ProductArchiveFieldPermissionGroup.objects.create(
            name="Filter reader",
            scopes={"employees": [{"id": "U-FILTER-READER"}]},
            field_permissions={"name": "readonly"},
        )
        product = ProductArchiveProduct.objects.create(
            name="Visible name", short_name="Hidden abbreviation", product_domain="Domain A",
        )
        ProductArchiveProductParameter.objects.create(code="restricted", product=product, scheme="Hidden parameter")

        for query, expected in (
            ({"name": "Visible"}, {product.pk}),
            ({"name": "abbreviation"}, set()),
            ({"parameter": "parameter"}, set()),
            ({"parameter": "parameter", "parameterFields": "scheme"}, set()),
            ({"q": "abbreviation"}, {product.pk}),
        ):
            with self.subTest(query=query):
                response = self.client.get("/api/product-archive/products/", {"productDomain": "Domain A", **query})
                self.assertEqual(response.status_code, 200, response.content)
                self.assertEqual({int(item["id"]) for item in response.json()["items"]}, expected)

        group.field_permissions = {"name": "readonly", "shortName": "readonly", "parameterInfo": "readonly"}
        group.save(update_fields=["field_permissions"])
        for query in ({"name": "abbreviation"}, {"parameter": "parameter", "parameterFields": "scheme"}):
            with self.subTest(granted=query):
                response = self.client.get("/api/product-archive/products/", {"productDomain": "Domain A", **query})
                self.assertEqual(response.status_code, 200, response.content)
                self.assertEqual([int(item["id"]) for item in response.json()["items"]], [product.pk])

    def test_product_patch_retires_stored_a0_key_without_losing_price_or_accepting_client_key(self):
        tree = ProductArchiveCategoryTree.objects.get(key="default")
        tree.items.append({"id": "COOP", "name": "合作设备", "children": []})
        tree.save()
        product = ProductArchiveProduct.objects.create(name="旧导入设备", product_domain="合作设备",
            payload={"priceInfo": {"bomPrice": "", "a0Base": "18250.00", "a0Factor": 0.6, "a1Factor": 0.93}})
        response = self.client.patch(f"/api/product-archive/products/{product.pk}/",
            data=json.dumps({"revision": views.item_revision(product), "name": "修改名称",
                             "priceInfo": {"a0Base": 1}}), content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertNotIn("a0Base", response.content.decode())
        product.refresh_from_db()
        self.assertNotIn("a0Base", product.payload["priceInfo"])
        self.assertEqual(product.payload["priceInfo"]["bomPrice"], "18250.00")
        self.assertEqual(product.payload["priceInfo"]["a0Factor"], 1)
        self.assertEqual(views.product_to_dict(product)["priceInfo"]["a0Auto"], 18250)
        response = self.client.patch(f"/api/product-archive/products/{product.pk}/",
            data=json.dumps({"revision": views.item_revision(product), "priceInfo": {"bomPrice": "", "a0Base": 999}}),
            content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertNotIn("a0Base", response.content.decode())
        product.refresh_from_db()
        self.assertNotIn("a0Base", product.payload["priceInfo"])
        self.assertEqual(views.product_to_dict(product)["priceInfo"]["a0Auto"], "")

    def test_all_collection_get_routes_are_live_and_never_set_auth_cookie(self):
        paths = (
            "/api/product-archive/bootstrap/?initial=1",
            "/api/product-archive/product-field-permissions/",
            "/api/product-archive/product-field-permissions/directory/",
            "/api/product-archive/price-factor-defaults/",
            "/api/product-archive/price-review-preferences/",
            "/api/product-archive/product-list-preferences/",
            "/api/product-archive/product-thumbnails/",
            "/api/product-archive/bom-permissions/",
            "/api/product-archive/bom-groups/",
            "/api/product-archive/products/",
            "/api/product-archive/commodities/",
            "/api/product-archive/parameters/",
            "/api/product-archive/sensitive-words/",
            "/api/product-archive/product-parameters/",
            "/api/product-archive/certificates/",
            "/api/product-archive/categories/",
            "/api/product-archive/history/",
        )
        for path in paths:
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertNotIn("mj_auth_token", response.cookies)
                self.assertTrue(response.json()["ok"])

    def test_price_review_preferences_are_private_to_the_authenticated_user(self):
        path = "/api/product-archive/price-review-preferences/"
        self.assertEqual(self.client.get(path).json()["hiddenFields"], [])

        saved = self.client.put(
            path,
            data=json.dumps({
                "userId": "U-SOMEONE-ELSE",
                "hiddenFields": [
                    "priceInfo.budgetAuto",
                    "priceInfo.a0Factor",
                    "priceInfo.budgetAuto",
                ],
            }),
            content_type="application/json",
        )
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved.json()["hiddenFields"], [
            "priceInfo.a0Factor",
            "priceInfo.budgetAuto",
        ])
        self.assertTrue(
            ProductArchivePriceReviewPreference.objects.filter(
                user_id="U-HTTP-ADMIN",
            ).exists()
        )
        self.assertFalse(
            ProductArchivePriceReviewPreference.objects.filter(
                user_id="U-SOMEONE-ELSE",
            ).exists()
        )

        second_identity = {
            **ADMIN_IDENTITY,
            "userId": "U-HTTP-SECOND",
            "actorUserId": "U-HTTP-SECOND",
        }
        self.introspection_mock.return_value = second_identity
        self.assertEqual(self.client.get(path).json()["hiddenFields"], [])
        second_saved = self.client.put(
            path,
            data=json.dumps({"hiddenFields": ["priceInfo.bomPrice"]}),
            content_type="application/json",
        )
        self.assertEqual(second_saved.status_code, 200)
        self.assertEqual(second_saved.json()["hiddenFields"], ["priceInfo.bomPrice"])

        self.introspection_mock.return_value = ADMIN_IDENTITY
        self.assertEqual(self.client.get(path).json()["hiddenFields"], [
            "priceInfo.a0Factor",
            "priceInfo.budgetAuto",
        ])

    def test_price_review_preferences_reject_invalid_fields(self):
        path = "/api/product-archive/price-review-preferences/"
        for payload in (
            {},
            {"hiddenFields": "priceInfo.a0Factor"},
            {"hiddenFields": [123]},
            {"hiddenFields": ["priceInfo.notAField"]},
            {"hiddenFields": ["priceInfo.bomLink"]},
        ):
            with self.subTest(payload=payload):
                response = self.client.put(
                    path,
                    data=json.dumps(payload),
                    content_type="application/json",
                )
                self.assertEqual(response.status_code, 400)

    def test_product_list_preferences_are_private_and_accept_dynamic_field_keys(self):
        path = "/api/product-archive/product-list-preferences/"
        self.assertEqual(self.client.get(path).json()["hiddenFields"], [])

        saved = self.client.put(
            path,
            data=json.dumps({
                "userId": "U-SOMEONE-ELSE",
                "hiddenFields": [
                    "name",
                    "customFields.color",
                    "commodity.field.%E9%95%BF%E5%BA%A6",
                    "name",
                ],
            }),
            content_type="application/json",
        )
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved.json()["hiddenFields"], [
            "name",
            "customFields.color",
            "commodity.field.%E9%95%BF%E5%BA%A6",
        ])
        self.assertTrue(
            ProductArchiveProductListPreference.objects.filter(user_id="U-HTTP-ADMIN").exists()
        )
        self.assertFalse(
            ProductArchiveProductListPreference.objects.filter(user_id="U-SOMEONE-ELSE").exists()
        )

        self.introspection_mock.return_value = {
            **ADMIN_IDENTITY,
            "userId": "U-HTTP-SECOND",
            "actorUserId": "U-HTTP-SECOND",
        }
        self.assertEqual(self.client.get(path).json()["hiddenFields"], [])

        self.introspection_mock.return_value = ADMIN_IDENTITY
        self.assertEqual(self.client.get(path).json()["hiddenFields"], [
            "name",
            "customFields.color",
            "commodity.field.%E9%95%BF%E5%BA%A6",
        ])

    def test_product_list_preferences_reject_malformed_field_keys(self):
        path = "/api/product-archive/product-list-preferences/"
        for payload in (
            {},
            {"hiddenFields": "name"},
            {"hiddenFields": [123]},
            {"hiddenFields": [""]},
            {"hiddenFields": ["invalid field"]},
            {"hiddenFields": ["x" * 257]},
            {"hiddenFields": [f"field-{index}" for index in range(501)]},
        ):
            with self.subTest(payload_type=type(payload.get("hiddenFields")).__name__):
                response = self.client.put(
                    path,
                    data=json.dumps(payload),
                    content_type="application/json",
                )
                self.assertEqual(response.status_code, 400)

    def test_price_factor_defaults_are_revisioned_and_do_not_rewrite_products(self):
        path = "/api/product-archive/price-factor-defaults/"
        initial = self.client.get(path)
        self.assertEqual(initial.status_code, 200)
        self.assertEqual(initial.json()["factors"], {
            "a0Factor": 0.6,
            "a1Factor": 0.9,
            "salespersonFactor": 1,
            "dealerFactor": 0.7,
            "budgetFactor": 1,
            "marketFactor": 0.7,
        })
        self.assertTrue(initial.json()["canManage"])
        revision = initial.json()["revision"]
        existing = ProductArchiveProduct.objects.create(
            kingdee_code="P-DEFAULT-EXISTING",
            name="Existing",
            product_domain="Domain A",
            payload={"priceInfo": {"a0Factor": 0.33}},
        )
        factors = {
            "a0Factor": "0.61",
            "a1Factor": "0.91",
            "salespersonFactor": "0.99",
            "dealerFactor": "0.71",
            "budgetFactor": "0.98",
            "marketFactor": "0.72",
        }

        saved = self.client.put(
            path,
            data=json.dumps({"revision": revision, "factors": factors}),
            content_type="application/json",
        )

        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved.json()["revision"], revision + 1)
        self.assertEqual(saved.json()["factors"], {
            key: float(value) for key, value in factors.items()
        })
        record = ProductArchivePriceFactorDefault.objects.get(key="default")
        self.assertEqual(str(record.dealer_factor), "0.71")
        existing.refresh_from_db()
        self.assertEqual(existing.payload["priceInfo"], {"a0Factor": 0.33})

        stale = self.client.put(
            path,
            data=json.dumps({"revision": revision, "factors": factors}),
            content_type="application/json",
        )
        self.assertEqual(stale.status_code, 409)

    def test_price_factor_defaults_validate_every_factor_and_require_admin(self):
        path = "/api/product-archive/price-factor-defaults/"
        initial = self.client.get(path).json()
        valid_factors = dict(initial["factors"])
        invalid_payloads = (
            {},
            {"factors": {}},
            {"factors": {**valid_factors, "a0Factor": ""}},
            {"factors": {**valid_factors, "a0Factor": "NaN"}},
            {"factors": {**valid_factors, "a0Factor": 0}},
            {"factors": {**valid_factors, "a0Factor": 101}},
        )
        for payload in invalid_payloads:
            with self.subTest(payload=payload):
                response = self.client.put(
                    path,
                    data=json.dumps({"revision": initial["revision"], **payload}),
                    content_type="application/json",
                )
                self.assertEqual(response.status_code, 400)

        self.introspection_mock.return_value = {
            **ADMIN_IDENTITY,
            "userId": "U-HTTP-REGULAR",
            "actorUserId": "U-HTTP-REGULAR",
            "isSystemAdmin": False,
            "canUseSystemAdmin": False,
        }
        visible = self.client.get(path)
        self.assertEqual(visible.status_code, 200)
        self.assertFalse(visible.json()["canManage"])
        denied = self.client.put(
            path,
            data=json.dumps({"revision": initial["revision"], "factors": valid_factors}),
            content_type="application/json",
        )
        self.assertEqual(denied.status_code, 403)

    def test_new_products_receive_current_defaults_without_overwriting_explicit_factors(self):
        defaults_path = "/api/product-archive/price-factor-defaults/"
        initial = self.client.get(defaults_path).json()
        factors = {
            "a0Factor": 0.61,
            "a1Factor": 0.91,
            "salespersonFactor": 0.99,
            "dealerFactor": 0.71,
            "budgetFactor": 0.98,
            "marketFactor": 0.72,
        }
        saved_defaults = self.client.put(
            defaults_path,
            data=json.dumps({"revision": initial["revision"], "factors": factors}),
            content_type="application/json",
        )
        self.assertEqual(saved_defaults.status_code, 200)

        defaulted = self.client.post(
            "/api/product-archive/products/",
            data=json.dumps({
                "kingdeeCode": "P-DEFAULT-NEW",
                "name": "Defaulted",
                "productDomain": "Domain A",
            }),
            content_type="application/json",
        )
        self.assertEqual(defaulted.status_code, 201)
        defaulted_price_info = defaulted.json()["item"]["priceInfo"]
        for key, expected in factors.items():
            self.assertEqual(defaulted_price_info[key], expected)

        partial = self.client.post(
            "/api/product-archive/products/",
            data=json.dumps({
                "kingdeeCode": "P-DEFAULT-PARTIAL",
                "name": "Partial",
                "productDomain": "Domain A",
                "priceInfo": {"a0Factor": 0.42, "dealerFactor": ""},
            }),
            content_type="application/json",
        )
        self.assertEqual(partial.status_code, 201)
        partial_price_info = partial.json()["item"]["priceInfo"]
        self.assertEqual(partial_price_info["a0Factor"], 0.42)
        self.assertEqual(partial_price_info["dealerFactor"], factors["dealerFactor"])
        for key in ("a1Factor", "salespersonFactor", "budgetFactor", "marketFactor"):
            self.assertEqual(partial_price_info[key], factors[key])

    def test_health_routes_reject_write_methods(self):
        csrf_client = Client(enforce_csrf_checks=True)
        for path in ("/api/health/", "/api/product-archive/health/"):
            with self.subTest(path=path, method="GET"):
                self.assertEqual(csrf_client.get(path).status_code, 200)
            with self.subTest(path=path, method="HEAD"):
                self.assertEqual(csrf_client.head(path).status_code, 200)
            for method in ("post", "put", "patch", "delete"):
                with self.subTest(path=path, method=method.upper()):
                    response = getattr(csrf_client, method)(
                        path,
                        data=json.dumps({}),
                        content_type="application/json",
                    )
                    self.assertEqual(response.status_code, 405)
                    self.assertEqual(response["Content-Type"], "application/json")

    @override_settings(DEBUG=False)
    def test_unknown_product_archive_api_returns_json_404(self):
        response = self.client.get("/api/product-archive/definitely-missing/")

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response["Content-Type"], "application/json")
        self.assertFalse(response.json()["ok"])
        self.assertEqual(response.json()["error"], "接口不存在")

    def test_product_other_information_round_trips_and_rejects_excess_decimals(self):
        created = self.client.post(
            "/api/product-archive/products/",
            data=json.dumps({
                "kingdeeCode": "HTTP-OTHER-INFO",
                "name": "HTTP其他信息产品",
                "shortName": "其他信息",
                "model": "OTHER-1",
                "unit": "台",
                "brand": "迈杰",
                "productDomain": "Domain A",
                "lifecycle": "新产品",
                "hasDebuggingFee": True,
                "debuggingFee": "12.34",
                "hasInstallationFee": True,
                "installationFee": "56.70",
            }, ensure_ascii=False),
            content_type="application/json",
        )

        self.assertEqual(created.status_code, 201)
        item = created.json()["item"]
        self.assertTrue(item["hasDebuggingFee"])
        self.assertEqual(item["debuggingFee"], "12.34")
        self.assertTrue(item["hasInstallationFee"])
        self.assertEqual(item["installationFee"], "56.7")

        item["hasDebuggingFee"] = False
        item["debuggingFee"] = "999.99"
        updated = self.client.put(
            f"/api/product-archive/products/{item['id']}/",
            data=json.dumps(item, ensure_ascii=False),
            content_type="application/json",
        )
        self.assertEqual(updated.status_code, 200)
        self.assertFalse(updated.json()["item"]["hasDebuggingFee"])
        self.assertEqual(updated.json()["item"]["debuggingFee"], "")

        invalid = dict(updated.json()["item"])
        invalid["hasInstallationFee"] = True
        invalid["installationFee"] = "1.234"
        rejected = self.client.put(
            f"/api/product-archive/products/{item['id']}/",
            data=json.dumps(invalid, ensure_ascii=False),
            content_type="application/json",
        )
        self.assertEqual(rejected.status_code, 400)
        self.assertEqual(rejected.json()["error"], "安装费最多保留2位小数")

    def test_real_commodity_create_update_patch_and_delete_routes(self):
        csrf_client = Client(
            enforce_csrf_checks=True,
            HTTP_SEC_FETCH_SITE="same-origin",
        )
        csrf_client.cookies["mj_auth_token"] = "test-token"
        product = ProductArchiveProduct.objects.create(
            kingdee_code="HTTP-COMMODITY-PRODUCT",
            name="HTTP商品产品",
            short_name="HTTP商品产品",
            product_domain="Domain A",
            level_two="二级分类",
            category="三级分类",
        )

        created = csrf_client.post(
            "/api/product-archive/commodities/",
            data=json.dumps({
                "shortName": "HTTP商品",
                "name": "HTTP商品名称",
                "fields": [],
                "productIds": [product.pk],
                "productValues": {},
            }),
            content_type="application/json",
        )
        self.assertEqual(created.status_code, 201)
        item = created.json()["item"]
        detail_path = f"/api/product-archive/commodities/{item['id']}/"

        updated = csrf_client.put(
            detail_path,
            data=json.dumps({
                "revision": item["revision"],
                "shortName": "HTTP商品",
                "name": "HTTP商品名称更新",
                "status": "启用",
                "fields": [],
                "productIds": [product.pk],
                "productValues": {},
            }),
            content_type="application/json",
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()["item"]["name"], "HTTP商品名称更新")

        patched = csrf_client.patch(
            detail_path,
            data=json.dumps({
                "revision": updated.json()["item"]["revision"],
                "shortName": "HTTP商品更新",
            }),
            content_type="application/json",
        )
        self.assertEqual(patched.status_code, 200)
        self.assertEqual(patched.json()["item"]["shortName"], "HTTP商品更新")

        deleted = csrf_client.delete(
            detail_path,
            data=json.dumps({"revision": patched.json()["item"]["revision"]}),
            content_type="application/json",
        )
        self.assertEqual(deleted.status_code, 200)
        self.assertTrue(deleted.json()["item"]["deleted"])

    def test_bom_groups_save_uses_revision_and_auth_org_revision(self):
        self.org_snapshot_mock.return_value = (
            [{"deptId": "D-1", "name": "研发部"}],
            [{"userId": "U-1", "name": "张三"}],
            7,
        )
        initial = self.client.get("/api/product-archive/bom-groups/")
        self.assertEqual(initial.status_code, 200)
        revision = initial.json()["revision"]

        stale_org_response = self.client.put(
            "/api/product-archive/bom-groups/",
            data=json.dumps({
                "revision": revision,
                "orgRevision": 6,
                "groups": [{
                    "name": "结构组",
                    "scopes": {"departments": [{"id": "D-1", "name": "研发部", "includeSubDepartments": True}]},
                }],
            }),
            content_type="application/json",
        )
        self.assertEqual(stale_org_response.status_code, 409)

        invalid_scope_response = self.client.put(
            "/api/product-archive/bom-permissions/",
            data=json.dumps({
                "revision": revision,
                "permissions": [
                    {"key": "administrator", "scopes": []},
                    {"key": "viewer", "scopes": {}},
                ],
            }),
            content_type="application/json",
        )
        self.assertEqual(invalid_scope_response.status_code, 400)

        saved = self.client.put(
            "/api/product-archive/bom-groups/",
            data=json.dumps({
                "revision": revision,
                "orgRevision": 7,
                "groups": [{
                    "name": "结构组",
                    "scopes": {
                        "departments": [{"id": "D-1", "name": "研发部", "includeSubDepartments": True}],
                        "employees": [{"id": "U-1", "name": "张三"}],
                    },
                }],
            }),
            content_type="application/json",
        )
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(ProductArchiveBomGroup.objects.count(), 1)
        group = ProductArchiveBomGroup.objects.get()
        self.assertEqual(group.name, "结构组")
        self.assertTrue(group.scopes["departments"][0]["includeSubDepartments"])

        stale_revision_response = self.client.put(
            "/api/product-archive/bom-groups/",
            data=json.dumps({"revision": revision, "groups": []}),
            content_type="application/json",
        )
        self.assertEqual(stale_revision_response.status_code, 409)

    def test_bom_permissions_save_uses_revision_and_auth_org_revision(self):
        self.org_snapshot_mock.return_value = (
            [{"deptId": "D-BOM", "name": "BOM部"}],
            [{"userId": "U-BOM", "name": "李四"}],
            11,
        )
        initial = self.client.get("/api/product-archive/bom-permissions/")
        self.assertEqual(initial.status_code, 200)
        revision = initial.json()["revision"]

        stale_org_response = self.client.put(
            "/api/product-archive/bom-permissions/",
            data=json.dumps({
                "revision": revision,
                "orgRevision": 10,
                "permissions": [
                    {
                        "key": "administrator",
                        "scopes": {"departments": [{"id": "D-BOM", "name": "BOM部"}]},
                    },
                    {"key": "viewer", "scopes": {}},
                ],
            }),
            content_type="application/json",
        )
        self.assertEqual(stale_org_response.status_code, 409)

        saved = self.client.put(
            "/api/product-archive/bom-permissions/",
            data=json.dumps({
                "revision": revision,
                "orgRevision": 11,
                "permissions": [
                    {
                        "key": "administrator",
                        "scopes": {
                            "departments": [{"id": "D-BOM", "name": "BOM部", "includeSubDepartments": True}],
                            "employees": [{"id": "U-BOM", "name": "李四"}],
                        },
                    },
                    {
                        "key": "viewer",
                        "scopes": {"excludedEmployees": [{"id": "U-BOM", "name": "李四"}]},
                    },
                ],
            }),
            content_type="application/json",
        )
        self.assertEqual(saved.status_code, 200)
        record = ProductArchiveBomPermission.objects.get(key="default")
        self.assertTrue(record.administrator_scopes["departments"][0]["includeSubDepartments"])
        self.assertEqual(record.administrator_scopes["employees"][0]["id"], "U-BOM")
        self.assertEqual(record.viewer_scopes["excludedEmployees"][0]["id"], "U-BOM")

        stale_revision_response = self.client.put(
            "/api/product-archive/bom-permissions/",
            data=json.dumps({
                "revision": revision,
                "permissions": [
                    {"key": "administrator", "scopes": {}},
                    {"key": "viewer", "scopes": {}},
                ],
            }),
            content_type="application/json",
        )
        self.assertEqual(stale_revision_response.status_code, 409)

    def test_real_product_route_create_update_delete_and_restore(self):
        created = self.client.post(
            "/api/product-archive/products/",
            data=json.dumps({"kingdeeCode": "P-HTTP", "name": "Before", "productDomain": "Domain A"}),
            content_type="application/json",
        )
        self.assertEqual(created.status_code, 201)
        created_item = created.json()["item"]
        product_id = created_item["id"]
        revision = created_item["revision"]

        updated = self.client.put(
            f"/api/product-archive/products/{product_id}/",
            data=json.dumps({"revision": revision, "name": "After", "productDomain": "Domain A"}),
            content_type="application/json",
        )
        self.assertEqual(updated.status_code, 200)
        deleted = self.client.delete(
            f"/api/product-archive/products/{product_id}/",
            data=json.dumps({"revision": updated.json()["item"]["revision"]}),
            content_type="application/json",
        )
        self.assertEqual(deleted.status_code, 200)
        restored = self.client.post(
            f"/api/product-archive/products/{product_id}/",
            data=json.dumps({"restore": True, "revision": deleted.json()["item"]["revision"]}),
            content_type="application/json",
        )
        self.assertEqual(restored.status_code, 200)
        self.assertFalse(restored.json()["item"]["deleted"])

    def test_real_parameter_certificate_binding_and_recycle_routes(self):
        product_response = self.client.post(
            "/api/product-archive/products/",
            data=json.dumps({"kingdeeCode": "P-HTTP-REL", "name": "Product", "productDomain": "Domain A"}),
            content_type="application/json",
        )
        self.assertEqual(product_response.status_code, 201)
        product = product_response.json()["item"]

        parameter_response = self.client.post(
            "/api/product-archive/parameters/",
            data=json.dumps({
                "id": "SP-HTTP",
                "bid": "Bid",
                "tender": "Tender",
                "scheme": "Scheme",
                "scope": "shared",
            }),
            content_type="application/json",
        )
        self.assertEqual(parameter_response.status_code, 201)
        parameter = parameter_response.json()["item"]
        parameter_update = self.client.patch(
            "/api/product-archive/parameters/SP-HTTP/",
            data=json.dumps({"revision": parameter["revision"], "bid": "Bid updated"}),
            content_type="application/json",
        )
        self.assertEqual(parameter_update.status_code, 200)
        parameter_delete = self.client.delete(
            "/api/product-archive/parameters/SP-HTTP/",
            data=json.dumps({"revision": parameter_update.json()["item"]["revision"]}),
            content_type="application/json",
        )
        self.assertEqual(parameter_delete.status_code, 200)
        parameter_restore = self.client.post(
            "/api/product-archive/parameters/SP-HTTP/",
            data=json.dumps({"restore": True, "revision": parameter_delete.json()["item"]["revision"]}),
            content_type="application/json",
        )
        self.assertEqual(parameter_restore.status_code, 200)

        product_parameter_response = self.client.post(
            "/api/product-archive/product-parameter-bindings/",
            data=json.dumps({
                "productId": product["id"],
                "productRevision": product["revision"],
                "parameters": [{
                    "id": "PP-HTTP",
                    "bid": "Unique bid",
                    "tender": "Unique tender",
                    "scheme": "Unique scheme",
                    "scope": "unique",
                }],
                "parameterOrder": ["PP-HTTP"],
            }),
            content_type="application/json",
        )
        self.assertEqual(product_parameter_response.status_code, 201)
        product_parameter = product_parameter_response.json()["items"][0]
        self.assertEqual(
            self.client.get("/api/product-archive/product-parameters/PP-HTTP/").status_code,
            200,
        )
        product_parameter_delete = self.client.delete(
            "/api/product-archive/product-parameters/PP-HTTP/",
            data=json.dumps({"revision": product_parameter["revision"]}),
            content_type="application/json",
        )
        self.assertEqual(product_parameter_delete.status_code, 200)

        certificate_response = self.client.post(
            "/api/product-archive/certificates/",
            data=json.dumps({
                "id": "CERT-HTTP",
                "name": "Certificate",
                "type": "CCC证书",
                "previewUrl": "data:application/pdf;base64,JVBERi0x",
                "previewFileName": "certificate.pdf",
                "previewFileType": "application/pdf",
            }),
            content_type="application/json",
        )
        self.assertEqual(certificate_response.status_code, 201)
        certificate = certificate_response.json()["item"]
        latest_product = product_parameter_delete.json()["related"]["products"][0]
        binding_response = self.client.post(
            "/api/product-archive/certificate-bindings/",
            data=json.dumps({
                "productId": product["id"],
                "productRevision": latest_product["revision"],
                "certificateIds": [certificate["id"]],
                "certificateRevisions": {certificate["id"]: certificate["revision"]},
                "bind": True,
            }),
            content_type="application/json",
        )
        self.assertEqual(binding_response.status_code, 200)
        bound_certificate = binding_response.json()["items"][0]
        self.assertEqual(bound_certificate["productIds"], [product["id"]])
        certificate_delete = self.client.delete(
            "/api/product-archive/certificates/CERT-HTTP/",
            data=json.dumps({"revision": bound_certificate["revision"]}),
            content_type="application/json",
        )
        self.assertEqual(certificate_delete.status_code, 200)
        certificate_restore = self.client.post(
            "/api/product-archive/certificates/CERT-HTTP/",
            data=json.dumps({"restore": True, "revision": certificate_delete.json()["item"]["revision"]}),
            content_type="application/json",
        )
        self.assertEqual(certificate_restore.status_code, 200)

    def test_real_upload_and_discard_routes(self):
        with TemporaryDirectory() as temporary_directory, override_settings(BASE_DIR=Path(temporary_directory)):
            upload = SimpleUploadedFile(
                "product.png",
                b"\x89PNG\r\n\x1a\nimage",
                content_type="image/png",
            )
            uploaded = self.client.post(
                "/api/product-archive/files/upload/",
                {"kind": "product-image", "file": upload},
            )
            self.assertEqual(uploaded.status_code, 201)
            item = uploaded.json()["item"]
            disk_path = Path(temporary_directory) / "files/product_archive" / item["relativePath"]
            self.assertTrue(disk_path.is_file())
            discarded = self.client.post(
                "/api/product-archive/files/discard/",
                data=json.dumps({"kind": "product-image", "url": item["url"]}),
                content_type="application/json",
            )
            self.assertEqual(discarded.status_code, 200)
            self.assertFalse(disk_path.exists())

    def test_introduction_video_upload_save_play_permissions_and_replacement(self):
        mp4 = b"\x00\x00\x00\x18ftypisom\x00\x00\x00\x00isom" + b"video bytes"
        path = "/api/product-archive/files/upload/"
        with TemporaryDirectory() as temporary_directory, override_settings(BASE_DIR=Path(temporary_directory)):
            upload = self.client.post(path, {
                "kind": "product-video",
                "file": SimpleUploadedFile("intro.mp4", mp4, content_type="video/mp4"),
            })
            self.assertEqual(upload.status_code, 201)
            video = upload.json()["item"]
            disk_path = Path(temporary_directory) / "files/product_archive" / video["relativePath"]
            self.assertEqual(video["fileType"], "video/mp4")
            self.assertTrue(disk_path.exists())
            created = self.client.post(
                "/api/product-archive/products/",
                data=json.dumps({
                    "kingdeeCode": "P-VIDEO",
                    "name": "Video Product",
                    "productDomain": "Domain A",
                    "introductionVideo": video,
                }),
                content_type="application/json",
            )
            self.assertEqual(created.status_code, 201)
            product = created.json()["item"]
            self.assertEqual(product["introductionVideo"]["fileName"], "intro.mp4")
            self.assertEqual(product["introductionVideo"]["size"], len(mp4))
            self.assertNotIn("introductionVideo", self.client.get("/api/product-archive/products/").json()["items"][0])

            video_url = product["introductionVideo"]["url"]
            response = self.client.get(video_url, HTTP_RANGE="bytes=4-11")
            self.assertEqual(response.status_code, 206)
            self.assertEqual(response["Content-Range"], f"bytes 4-11/{len(mp4)}")
            self.assertEqual(b"".join(response.streaming_content), mp4[4:12])
            invalid_range = self.client.get(video_url, HTTP_RANGE="bytes=999-1000")
            self.assertEqual(invalid_range.status_code, 416)
            self.assertEqual(self.client.get(video_url.split("?", 1)[0]).status_code, 403)

            with patch.object(views, "request_is_product_archive_admin", return_value=False), patch.object(
                views, "product_in_managed_domain_scope", return_value=True,
            ), patch.object(
                views, "effective_product_field_permissions",
                return_value={"introductionVideo": "hidden", "imageData": "edit"},
            ):
                self.assertEqual(self.client.get(video_url).status_code, 403)
                detail = self.client.get(f"/api/product-archive/products/{product['id']}/")
                self.assertNotIn("introductionVideo", detail.json()["item"])
                denied = self.client.post(path, {
                    "kind": "product-video",
                    "file": SimpleUploadedFile("intro.mp4", mp4, content_type="video/mp4"),
                })
                self.assertEqual(denied.status_code, 403)

            with patch.object(views, "request_is_product_archive_admin", return_value=False), patch.object(
                views, "product_in_managed_domain_scope", return_value=True,
            ), patch.object(
                views, "effective_product_field_permissions",
                return_value={"introductionVideo": "readonly"},
            ):
                readable = self.client.get(video_url)
                self.assertEqual(readable.status_code, 200)
                preserved = views.preserve_non_editable_product_fields(
                    ProductArchiveProduct.objects.get(pk=product["id"]),
                    {**product, "introductionVideo": {}},
                    {"introductionVideo": "readonly"},
                )
                self.assertEqual(
                    views.local_file_relative_path(preserved["introductionVideo"]["url"]),
                    video["relativePath"],
                )
                self.assertEqual(self.client.post(path, {
                    "kind": "product-video",
                    "file": SimpleUploadedFile("intro.mp4", mp4, content_type="video/mp4"),
                }).status_code, 403)
                self.assertEqual(self.client.post(
                    "/api/product-archive/files/discard/",
                    data=json.dumps({"kind": "product-video", "url": video_url}),
                    content_type="application/json",
                ).status_code, 403)

            self.assertEqual(self.client.post(
                "/api/product-archive/files/discard/",
                data=json.dumps({"kind": "product-video", "url": video_url}),
                content_type="application/json",
            ).status_code, 409)
            with self.captureOnCommitCallbacks(execute=True):
                replaced = self.client.put(
                    f"/api/product-archive/products/{product['id']}/",
                    data=json.dumps({**product, "introductionVideo": {}, "revision": product["revision"]}),
                    content_type="application/json",
                )
                self.assertEqual(replaced.status_code, 200)
                self.assertTrue(disk_path.exists())
            self.assertFalse(disk_path.exists())

    def test_introduction_video_upload_rejects_spoofed_files_and_oversize(self):
        mp4 = b"\x00\x00\x00\x18ftypisom\x00\x00\x00\x00isom"
        path = "/api/product-archive/files/upload/"
        with TemporaryDirectory() as temporary_directory, override_settings(BASE_DIR=Path(temporary_directory)):
            for filename, contents, content_type in (
                ("fake.mp4", b"<script>alert(1)</script>", "video/mp4"),
                ("fake.webm", mp4, "video/webm"),
                ("fake.mp4", mp4, "image/png"),
            ):
                with self.subTest(filename=filename, content_type=content_type):
                    response = self.client.post(path, {
                        "kind": "product-video",
                        "file": SimpleUploadedFile(filename, contents, content_type=content_type),
                    })
                    self.assertEqual(response.status_code, 400)
            with patch.object(views, "PRODUCT_ARCHIVE_VIDEO_MAX_SIZE", len(mp4) - 1):
                self.assertEqual(self.client.post(path, {
                    "kind": "product-video",
                    "file": SimpleUploadedFile("huge.mp4", mp4, content_type="video/mp4"),
                }).status_code, 413)
            self.assertEqual(self.client.post(
                "/api/product-archive/products/",
                data=json.dumps({
                    "kingdeeCode": "P-FORGED-VIDEO", "name": "Bad video", "productDomain": "Domain A",
                    "introductionVideo": {"url": "https://example.com/video.mp4"},
                }),
                content_type="application/json",
            ).status_code, 400)

    def test_introduction_video_migration_inherits_animation_permissions(self):
        config, _ = ProductArchiveDomainFieldConfig.objects.update_or_create(
            key="default",
            defaults={"items": {"Domain A": ["documentUrls.video", "name"], "Domain B": ["name"]}},
        )
        group = ProductArchiveFieldPermissionGroup.objects.create(
            name="Video Readers",
            field_permissions={"documentUrls.video": "readonly"},
            payload={"domainFieldPermissions": {
                "Domain A": {"documentUrls.video": "edit"},
                "Domain B": {"documentUrls.video": "hidden", "introductionVideo": "readonly"},
            }},
        )
        migration = importlib.import_module("product_archive.migrations.0067_product_introduction_video_permissions")
        migration.inherit_video_permissions(apps, None)
        config.refresh_from_db()
        group.refresh_from_db()
        self.assertIn("introductionVideo", config.items["Domain A"])
        self.assertNotIn("introductionVideo", config.items["Domain B"])
        self.assertEqual(group.field_permissions["introductionVideo"], "readonly")
        self.assertEqual(group.payload["domainFieldPermissions"]["Domain A"]["introductionVideo"], "edit")
        self.assertEqual(group.payload["domainFieldPermissions"]["Domain B"]["introductionVideo"], "readonly")

    def test_product_image_upload_returns_bounded_thumbnail_and_preview(self):
        image_buffer = io.BytesIO()
        Image.new("RGB", (1800, 1200), color=(48, 112, 176)).save(image_buffer, format="PNG")
        image_buffer.seek(0)

        with TemporaryDirectory() as temporary_directory, override_settings(BASE_DIR=Path(temporary_directory)):
            uploaded = self.client.post(
                "/api/product-archive/files/upload/",
                {
                    "kind": "product-image",
                    "slot": "cover",
                    "file": SimpleUploadedFile("cover.png", image_buffer.getvalue(), content_type="image/png"),
                },
            )

        self.assertEqual(uploaded.status_code, 201)
        item = uploaded.json()["item"]
        self.assertTrue(item["thumbnailData"].startswith("data:image/jpeg;base64,"))
        self.assertTrue(item["previewData"].startswith("data:image/jpeg;base64,"))
        self.assertLessEqual(len(base64.b64decode(item["thumbnailData"].split(",", 1)[1])), 500 * 1024)
        self.assertLessEqual(len(base64.b64decode(item["previewData"].split(",", 1)[1])), 1024 * 1024)

    def test_product_thumbnail_batch_embeds_compact_images_in_one_response(self):
        image_buffer = io.BytesIO()
        Image.new("RGB", (1800, 1200), color=(48, 112, 176)).save(image_buffer, format="PNG")
        image_data = "data:image/png;base64," + base64.b64encode(image_buffer.getvalue()).decode("ascii")
        product = ProductArchiveProduct.objects.create(
            kingdee_code="P-CATEGORY-THUMB",
            name="Category thumbnail",
            product_domain="Domain A",
            payload={
                "kingdeeCode": "P-CATEGORY-THUMB",
                "productDomain": "Domain A",
                "imageData": image_data,
            },
        )

        with TemporaryDirectory() as temporary_directory, override_settings(BASE_DIR=Path(temporary_directory)):
            self.introspection_mock.reset_mock()
            response = self.client.get(
                "/api/product-archive/product-thumbnails/",
                {"ids": f"{product.pk},999999"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "private, no-store")
        self.assertEqual(self.introspection_mock.call_count, 1)
        items = response.json()["items"]
        self.assertEqual([item["id"] for item in items], [product.pk])
        self.assertTrue(items[0]["imageThumb"].startswith("data:image/jpeg;base64,"))
        rendered = base64.b64decode(items[0]["imageThumb"].split(",", 1)[1])
        self.assertLessEqual(len(rendered), 100 * 1024)
        with Image.open(io.BytesIO(rendered)) as thumbnail:
            self.assertLessEqual(thumbnail.width, 128)
            self.assertLessEqual(thumbnail.height, 128)

    def test_product_thumbnail_batch_rejects_more_than_one_hundred_ids(self):
        response = self.client.get(
            "/api/product-archive/product-thumbnails/",
            {"ids": ",".join(str(value) for value in range(1, 102))},
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("最多读取100张", response.json()["message"])

    def test_unsupported_methods_return_405(self):
        requests = (
            ("post", "/api/product-archive/history/"),
            ("get", "/api/product-archive/certificate-bindings/"),
            ("get", "/api/product-archive/parameter-bindings/"),
            ("delete", "/api/product-archive/categories/"),
            ("delete", "/api/product-archive/product-field-permissions/"),
            ("put", "/api/product-archive/sensitive-words/"),
        )
        for method, path in requests:
            with self.subTest(method=method, path=path):
                response = getattr(self.client, method)(path, content_type="application/json")
                self.assertEqual(response.status_code, 405)

    def test_missing_auth_is_rejected_for_api_and_signed_files(self):
        anonymous = Client()
        self.assertEqual(anonymous.get("/api/product-archive/products/").status_code, 401)
        self.assertEqual(
            anonymous.get(signed_file_url("product_images/missing.png")).status_code,
            401,
        )

    def test_non_finite_and_deep_json_return_400(self):
        for body in ('{"id":"P-NAN","name":NaN}', '{"id":"P-INF","name":Infinity}'):
            with self.subTest(body=body):
                response = self.client.post(
                    "/api/product-archive/products/",
                    data=body,
                    content_type="application/json",
                )
                self.assertEqual(response.status_code, 400)
        deep_body = '{"value":' * 1100 + "null" + "}" * 1100
        deep_response = self.client.put(
            "/api/product-archive/categories/",
            data=deep_body,
            content_type="application/json",
        )
        self.assertEqual(deep_response.status_code, 400)

    @patch("product_archive.views.get_auth_user_department_ids", side_effect=AuthOrgClientError("offline"))
    def test_auth_organization_outage_returns_503_instead_of_empty_permissions(self, _get_departments):
        self.introspection_mock.return_value = {
            "ok": True,
            "userId": "U-DEPARTMENT",
            "name": "Department user",
            "actorUserId": "U-DEPARTMENT",
            "isProxying": False,
            "isSystemAdmin": False,
            "canUseSystemAdmin": False,
        }
        ProductArchiveFieldPermissionGroup.objects.create(
            name="Department group",
            scopes={"departments": [{"id": "D-1", "name": "产品部"}]},
            field_permissions={"name": "readonly"},
        )
        response = self.client.get("/api/product-archive/products/")
        self.assertEqual(response.status_code, 503)
        self.assertIn("Auth 组织架构暂时不可用", response.json()["message"])

    def test_signed_file_requires_both_session_and_valid_signature(self):
        with TemporaryDirectory() as temporary_directory, override_settings(BASE_DIR=Path(temporary_directory)):
            file_path = Path(temporary_directory) / "files/product_archive/product_images/test.png"
            file_path.parent.mkdir(parents=True)
            file_path.write_bytes(b"\x89PNG\r\n\x1a\n")
            url = signed_file_url("product_images/test.png")
            self.assertEqual(self.client.get(url).status_code, 200)
            self.assertEqual(self.client.get(urlsplit(url).path + "?token=invalid").status_code, 403)

    def test_signed_file_still_respects_product_domain_permissions(self):
        self.introspection_mock.return_value = {
            "ok": True,
            "userId": "U-FILE-SCOPED",
            "name": "File scoped user",
            "actorUserId": "U-FILE-SCOPED",
            "isProxying": False,
            "isSystemAdmin": False,
            "canUseSystemAdmin": False,
        }
        tree = ProductArchiveCategoryTree.objects.get(key="default")
        tree.items = [
            {"id": "DOMAIN-A", "name": "Domain A", "children": []},
            {"id": "DOMAIN-B", "name": "Domain B", "children": []},
        ]
        tree.save(update_fields=["items", "updated_at"])
        ProductArchiveFieldPermissionGroup.objects.create(
            name="Domain A file reader",
            scopes={
                "employees": [{"id": "U-FILE-SCOPED", "name": "Reader"}],
                "managedDomains": [{"id": "DOMAIN-A", "name": "Domain A"}],
            },
            field_permissions={"imageData": "readonly"},
        )
        ProductArchiveProduct.objects.create(
            kingdee_code="P-FILE-DENIED",
            name="Denied file",
            product_domain="Domain B",
            payload={
                "kingdeeCode": "P-FILE-DENIED",
                "productDomain": "Domain B",
                "imageData": "/files/product_archive/product_images/denied.png",
            },
        )
        with TemporaryDirectory() as temporary_directory, override_settings(BASE_DIR=Path(temporary_directory)):
            file_path = Path(temporary_directory) / "files/product_archive/product_images/denied.png"
            file_path.parent.mkdir(parents=True)
            file_path.write_bytes(b"\x89PNG\r\n\x1a\n")
            response = self.client.get(signed_file_url("product_images/denied.png"))
        self.assertEqual(response.status_code, 403)


class ProductArchiveConcurrencyAndScopeTests(TestCase):
    def setUp(self):
        self.factory = AdminRequestFactory()
        ProductArchiveCategoryTree.objects.create(
            key="default",
            items=[
                {"id": "DOMAIN-A", "name": "Domain A", "children": []},
                {"id": "DOMAIN-B", "name": "Domain B", "children": []},
            ],
        )

    @staticmethod
    def body(response):
        return json.loads(response.content.decode("utf-8"))

    def request(self, method, path, payload, user_id=""):
        request = getattr(self.factory, method)(
            path,
            data=json.dumps(payload),
            content_type="application/json",
        )
        return set_business_identity(request, user_id) if user_id else request

    def test_permission_and_category_stale_saves_return_409(self):
        permission_revision = views.configuration_revision_value(views.PRODUCT_PERMISSION_CONFIGURATION_KEY)
        system_group = {
            "name": views.PRODUCT_ARCHIVE_SYSTEM_ADMIN_GROUP_NAME,
            "scopes": {},
            "fieldPermissions": {},
        }
        first_permission = views.product_field_permissions(self.request(
            "put",
            "/api/product-archive/product-field-permissions/",
            {"revision": permission_revision, "fields": [], "groups": [system_group, {"name": "A", "scopes": {}, "fieldPermissions": {}}]},
        ))
        self.assertEqual(first_permission.status_code, 200)
        stale_permission = views.product_field_permissions(self.request(
            "put",
            "/api/product-archive/product-field-permissions/",
            {"revision": permission_revision, "fields": [], "groups": [system_group, {"name": "B", "scopes": {}, "fieldPermissions": {}}]},
        ))
        self.assertEqual(stale_permission.status_code, 409)
        self.assertFalse(ProductArchiveFieldPermissionGroup.objects.filter(name="B").exists())

        category_revision = views.configuration_revision_value(views.PRODUCT_CATEGORY_CONFIGURATION_KEY)
        first_category = views.categories(self.request(
            "put",
            "/api/product-archive/categories/",
            {"revision": category_revision, "items": [{"id": "DOMAIN-A", "name": "Domain A", "children": []}]},
        ))
        self.assertEqual(first_category.status_code, 200)
        stale_category = views.categories(self.request(
            "put",
            "/api/product-archive/categories/",
            {"revision": category_revision, "items": [{"id": "DOMAIN-B", "name": "Stale", "children": []}]},
        ))
        self.assertEqual(stale_category.status_code, 409)

    def test_malformed_or_duplicate_category_tree_is_rejected_without_data_loss(self):
        revision = views.configuration_revision_value(views.PRODUCT_CATEGORY_CONFIGURATION_KEY)
        invalid_trees = (
            [{"id": "A", "name": "A", "children": [None]}],
            [{"id": "A", "name": "A"}, {"id": "A", "name": "B"}],
            [{"id": "A", "name": "重复"}, {"id": "B", "name": "重复"}],
            [{"id": "A", "name": "A", "children": [{
                "id": "B",
                "name": "B",
                "children": [{"id": "C", "name": "C", "children": [{
                    "id": "D", "name": "D", "children": [{"id": "E", "name": "E"}],
                }]}],
            }]}],
        )
        original = views.current_category_tree_items()
        for items in invalid_trees:
            with self.subTest(items=items):
                response = views.categories(self.request(
                    "put",
                    "/api/product-archive/categories/",
                    {"revision": revision, "items": items},
                ))
                self.assertEqual(response.status_code, 400)
                self.assertEqual(views.current_category_tree_items(), original)

    def test_product_api_rejects_nonexistent_category_paths(self):
        response = views.products(self.request(
            "post",
            "/api/product-archive/products/",
            {
                "kingdeeCode": "P-BAD-CATEGORY",
                "name": "Bad category",
                "productDomain": "Domain A",
                "levelTwo": "Missing",
            },
        ))
        self.assertEqual(response.status_code, 400)
        self.assertFalse(ProductArchiveProduct.objects.filter(kingdee_code="P-BAD-CATEGORY").exists())

    def test_category_rename_updates_product_and_writes_history(self):
        product = ProductArchiveProduct.objects.create(
            kingdee_code="P-CATEGORY-HISTORY",
            name="Category history",
            product_domain="Domain A",
            payload={"kingdeeCode": "P-CATEGORY-HISTORY", "productDomain": "Domain A"},
        )
        response = views.categories(self.request(
            "put",
            "/api/product-archive/categories/",
            {
                "revision": views.configuration_revision_value(views.PRODUCT_CATEGORY_CONFIGURATION_KEY),
                "items": [
                    {"id": "DOMAIN-A", "name": "Domain A renamed", "children": []},
                    {"id": "DOMAIN-B", "name": "Domain B", "children": []},
                ],
            },
        ))
        self.assertEqual(response.status_code, 200)
        product.refresh_from_db()
        self.assertEqual(product.product_domain, "Domain A renamed")
        category_node_id = product.category_node_id
        self.assertIsNotNone(category_node_id)
        self.assertEqual(len(self.body(response)["historyItems"]), 1)
        self.assertTrue(ProductArchiveHistory.objects.filter(
            target_type="product",
            target_id=str(product.pk),
            action="调整产品分类",
        ).exists())

        second_response = views.categories(self.request(
            "put",
            "/api/product-archive/categories/",
            {
                "revision": views.configuration_revision_value(views.PRODUCT_CATEGORY_CONFIGURATION_KEY),
                "items": [
                    {"id": "DOMAIN-A", "name": "Domain A final", "children": []},
                    {"id": "DOMAIN-B", "name": "Domain B", "children": []},
                ],
            },
        ))
        self.assertEqual(second_response.status_code, 200)
        product.refresh_from_db()
        self.assertEqual(product.product_domain, "Domain A final")
        self.assertEqual(product.category_node_id, category_node_id)

    def test_category_save_rejects_regenerated_ids_without_losing_bindings(self):
        product = ProductArchiveProduct.objects.create(
            kingdee_code="P-CATEGORY-STABLE-ID",
            name="Stable category binding",
            product_domain="Domain A",
            payload={"kingdeeCode": "P-CATEGORY-STABLE-ID", "productDomain": "Domain A"},
        )
        response = views.categories(self.request(
            "put",
            "/api/product-archive/categories/",
            {
                "revision": views.configuration_revision_value(views.PRODUCT_CATEGORY_CONFIGURATION_KEY),
                "items": [{"id": "REGENERATED-ID", "name": "Domain A", "children": []}],
            },
        ))
        self.assertEqual(response.status_code, 409)
        product.refresh_from_db()
        self.assertEqual(product.product_domain, "Domain A")
        self.assertIsNone(product.category_node_id)
        self.assertEqual(views.current_category_tree_items()[0]["id"], "DOMAIN-A")

    def test_existing_resources_require_revision_for_update(self):
        product = ProductArchiveProduct.objects.create(
            kingdee_code="P-REQUIRED-REVISION",
            name="Product",
            product_domain="Domain A",
            payload={"kingdeeCode": "P-REQUIRED-REVISION", "productDomain": "Domain A"},
        )
        parameter = ProductArchiveProductParameter.objects.create(
            code="PP-REQUIRED-REVISION",
            product=product,
            payload={"id": "PP-REQUIRED-REVISION", "productId": product.pk},
        )
        certificate = ProductArchiveCertificate.objects.create(
            code="CERT-REQUIRED-REVISION",
            name="Certificate",
            material_type="CCC证书",
            preview_url="data:application/pdf;base64,JVBERi0x",
            preview_file_name="certificate.pdf",
            preview_file_type="application/pdf",
            payload={
                "id": "CERT-REQUIRED-REVISION",
                "type": "CCC证书",
                "previewUrl": "data:application/pdf;base64,JVBERi0x",
                "previewFileName": "certificate.pdf",
                "previewFileType": "application/pdf",
            },
        )
        responses = (
            views.product_detail(self.request(
                "put",
                f"/api/product-archive/products/{product.pk}/",
                {"name": "Changed", "productDomain": "Domain A"},
            ), product.pk),
            views.product_parameter_detail(self.request(
                "put",
                f"/api/product-archive/product-parameters/{parameter.code}/",
                {"id": parameter.code, "productId": product.pk, "bid": "Changed"},
            ), parameter.code),
            views.certificate_detail(self.request(
                "put",
                f"/api/product-archive/certificates/{certificate.code}/",
                {**certificate.payload, "name": "Changed"},
            ), certificate.code),
        )
        self.assertEqual([response.status_code for response in responses], [409, 409, 409])

    def test_duplicate_permission_names_are_rejected(self):
        response = views.product_field_permissions(self.request(
            "put",
            "/api/product-archive/product-field-permissions/",
            {
                "revision": views.configuration_revision_value(views.PRODUCT_PERMISSION_CONFIGURATION_KEY),
                "fields": [],
                "groups": [
                    {"name": "重复组", "scopes": {}, "fieldPermissions": {}},
                    {"name": "重复组", "scopes": {}, "fieldPermissions": {}},
                ],
            },
        ))
        self.assertEqual(response.status_code, 400)

    def test_permission_settings_reject_malformed_scopes_and_stale_org_revision(self):
        revision = views.configuration_revision_value(views.PRODUCT_PERMISSION_CONFIGURATION_KEY)
        malformed = views.product_field_permissions(self.request(
            "put",
            "/api/product-archive/product-field-permissions/",
            {
                "revision": revision,
                "fields": [],
                "groups": [{
                    "name": "Malformed",
                    "scopes": {"managedDomains": [{"name": "Domain A"}]},
                    "fieldPermissions": {},
                }],
            },
        ))
        self.assertEqual(malformed.status_code, 400)

        with patch(
            "product_archive.views.get_auth_organization_snapshot",
            return_value=([], [], 2),
        ):
            stale = views.product_field_permissions(self.request(
                "put",
                "/api/product-archive/product-field-permissions/",
                {
                    "revision": revision,
                    "orgRevision": 1,
                    "fields": [],
                    "groups": [{
                        "name": views.PRODUCT_ARCHIVE_SYSTEM_ADMIN_GROUP_NAME,
                        "scopes": {"employees": [{"id": "U-STALE", "name": "Stale"}]},
                        "fieldPermissions": {},
                    }],
                },
            ))
        self.assertEqual(stale.status_code, 409)

    def test_member_exclusions_survive_legacy_saves_and_apply_only_to_the_selected_group(self):
        path = "/api/product-archive/product-field-permissions/"
        departments = [
            {"deptId": "D-PARENT"},
            {"deptId": "D-CHILD", "parentDeptId": "D-PARENT"},
        ]
        person = {"userId": "U-EXCLUDED", "name": "排除成员"}
        inherited_person = {"userId": "U-INHERITED", "name": "部门成员"}
        payload = {
            "revision": views.configuration_revision_value(views.PRODUCT_PERMISSION_CONFIGURATION_KEY),
            "orgRevision": 7,
            "fields": [],
            "groups": [
                {"name": views.PRODUCT_ARCHIVE_SYSTEM_ADMIN_GROUP_NAME, "scopes": {}, "fieldPermissions": {}},
                {
                    "name": "部门组",
                    "scopes": {
                        "departments": [{"id": "D-PARENT", "includeSubDepartments": True}],
                        "employees": [person],
                        "excludedEmployees": [person],
                    },
                    "fieldPermissions": {"name": "edit"},
                    "domainFieldPermissions": {"Domain A": {"name": "edit"}},
                },
                {
                    "name": "直接授权组",
                    "scopes": {"employees": [person]},
                    "fieldPermissions": {"name": "readonly"},
                    "domainFieldPermissions": {"Domain A": {"name": "readonly"}},
                },
            ],
        }

        def permission_for(user_id):
            request = set_business_identity(self.factory.get(path), user_id, ["D-CHILD"])
            return views.effective_product_field_permissions(request, "Domain A")["name"]

        with patch.object(views, "get_auth_organization_snapshot", return_value=(departments, [person, inherited_person], 7)), patch.object(
            views, "get_auth_departments_snapshot", return_value=(departments, 7),
        ):
            denied = views.product_field_permissions(self.request("put", path, payload, user_id=person["userId"]))
            self.assertEqual(denied.status_code, 403)
            saved = views.product_field_permissions(self.request("put", path, payload))
            self.assertEqual(saved.status_code, 200, self.body(saved))
            saved_config = self.body(saved)
            self.assertTrue(saved_config["supportsMemberExclusions"])
            self.assertEqual(permission_for(person["userId"]), "readonly")
            self.assertEqual(permission_for(inherited_person["userId"]), "edit")

            payload.update(revision=saved_config["revision"], groups=saved_config["groups"])
            group = next(group for group in payload["groups"] if group["name"] == "部门组")
            group["scopes"].pop("excludedEmployees")
            legacy_save = views.product_field_permissions(self.request("put", path, payload))
            self.assertEqual(legacy_save.status_code, 200, self.body(legacy_save))
            self.assertEqual(permission_for(person["userId"]), "readonly")

            latest = self.body(legacy_save)
            payload.update(revision=latest["revision"], groups=latest["groups"])
            group = next(group for group in payload["groups"] if group["name"] == "部门组")
            group["scopes"]["excludedEmployees"] = []
            restored = views.product_field_permissions(self.request("put", path, payload))
            self.assertEqual(restored.status_code, 200, self.body(restored))
            self.assertEqual(permission_for(person["userId"]), "edit")

    def test_product_parameter_order_patch_preserves_full_product_payload(self):
        product = ProductArchiveProduct.objects.create(
            kingdee_code="P-ORDER-PATCH",
            name="Order patch",
            product_domain="Domain A",
            payload={
                "kingdeeCode": "P-ORDER-PATCH",
                "name": "Order patch",
                "productDomain": "Domain A",
                "packageInfo": "Must stay",
                "documentUrls": {"manual": "https://example.com/manual.pdf"},
                "priceInfo": {"bomPrice": 123},
                "parameterOrder": [],
            },
        )
        response = views.product_detail(self.request(
            "patch",
            f"/api/product-archive/products/{product.pk}/",
            {"revision": views.item_revision(product), "parameterOrder": ["PP-1"]},
        ), product.pk)
        self.assertEqual(response.status_code, 200)
        product.refresh_from_db()
        self.assertEqual(product.payload["packageInfo"], "Must stay")
        self.assertEqual(product.payload["documentUrls"]["manual"], "https://example.com/manual.pdf")
        self.assertEqual(product.payload["priceInfo"]["bomPrice"], 123)
        self.assertEqual(product.payload["parameterOrder"], ["PP-1"])

    def test_repeated_certificate_binding_is_a_noop(self):
        product = ProductArchiveProduct.objects.create(
            kingdee_code="P-CERT-NOOP",
            name="Product",
            product_domain="Domain A",
            payload={"kingdeeCode": "P-CERT-NOOP", "productDomain": "Domain A"},
        )
        certificate = ProductArchiveCertificate.objects.create(
            code="CERT-NOOP",
            name="Certificate",
            product_ids=[product.pk],
            owner_product_id=product.pk,
            payload={"id": "CERT-NOOP", "productIds": [product.pk], "ownerProductId": product.pk},
        )
        views.sync_certificate_product_bindings(certificate, [product.pk], product.pk)
        original_revision = views.item_revision(certificate)
        response = views.certificate_bindings(self.request(
            "post",
            "/api/product-archive/certificate-bindings/",
            {
                "productId": product.pk,
                "productRevision": views.item_revision(product),
                "certificateIds": [certificate.code],
                "certificateRevisions": {certificate.code: original_revision},
                "bind": True,
            },
        ))
        self.assertEqual(response.status_code, 200)
        certificate.refresh_from_db()
        self.assertEqual(views.item_revision(certificate), original_revision)
        self.assertEqual(self.body(response)["historyItems"], [])

    def test_sensitive_word_update_and_delete_reject_stale_revision(self):
        item = ProductArchiveSensitiveWord.objects.create(word="测试", normalized_word="测试")
        original_revision = views.item_revision(item)
        updated = views.sensitive_word_detail(self.request(
            "put",
            f"/api/product-archive/sensitive-words/{item.pk}/",
            {"word": "更新", "revision": original_revision},
        ), item.pk)
        self.assertEqual(updated.status_code, 200)
        stale_delete = views.sensitive_word_detail(self.request(
            "delete",
            f"/api/product-archive/sensitive-words/{item.pk}/",
            {"revision": original_revision},
        ), item.pk)
        self.assertEqual(stale_delete.status_code, 409)
        self.assertTrue(ProductArchiveSensitiveWord.objects.filter(pk=item.pk).exists())

    def test_history_hides_product_parameter_and_certificate_from_other_domain(self):
        editor_id = "U-DOMAIN-A"
        ProductArchiveFieldPermissionGroup.objects.create(
            name="Domain A reader",
            scopes={
                "employees": [{"id": editor_id, "name": "Reader"}],
                "managedDomains": [{"id": "DOMAIN-A", "name": "Domain A"}],
            },
            field_permissions={"parameterInfo": "readonly", "certificateInfo": "readonly", "name": "readonly"},
        )
        product_a = ProductArchiveProduct.objects.create(kingdee_code="P-A", name="A", product_domain="Domain A")
        product_b = ProductArchiveProduct.objects.create(kingdee_code="P-B", name="B", product_domain="Domain B")
        parameter_a = ProductArchiveProductParameter.objects.create(code="PP-A", product=product_a)
        parameter_b = ProductArchiveProductParameter.objects.create(code="PP-B", product=product_b)
        certificate_a = ProductArchiveCertificate.objects.create(code="CERT-A", name="A")
        certificate_b = ProductArchiveCertificate.objects.create(code="CERT-B", name="B")
        views.save_certificate_product_ids(certificate_a, [product_a.pk], product_a.pk)
        views.save_certificate_product_ids(certificate_b, [product_b.pk], product_b.pk)
        for target_type, target_id in (
            ("parameter", parameter_a.code),
            ("parameter", parameter_b.code),
            ("certificate", certificate_a.code),
            ("certificate", certificate_b.code),
        ):
            ProductArchiveHistory.objects.create(
                code=f"H-{target_id}",
                target_type=target_type,
                target_id=target_id,
                action="测试",
            )
        request = set_business_identity(self.factory.get("/api/product-archive/history/"), editor_id)
        target_ids = {item["targetId"] for item in self.body(views.history(request))["items"]}
        self.assertEqual(target_ids, {"PP-A", "CERT-A"})

    @patch("product_archive.views.get_auth_user_department_ids", side_effect=AuthOrgClientError("offline"))
    def test_direct_employee_scope_does_not_call_auth_organization(self, get_departments):
        ProductArchiveFieldPermissionGroup.objects.create(
            name="Employee",
            scopes={"employees": [{"id": "U-DIRECT", "name": "Direct"}]},
            field_permissions={"name": "readonly"},
        )
        request = set_business_identity(self.factory.get("/api/product-archive/products/"), "U-DIRECT")
        request.auth_department_ids = None
        response = views.products(request)
        self.assertEqual(response.status_code, 200)
        get_departments.assert_not_called()

    def test_orphan_cleanup_keeps_referenced_files(self):
        with TemporaryDirectory() as temporary_directory, override_settings(BASE_DIR=Path(temporary_directory)):
            root = Path(temporary_directory) / "files/product_archive/product_images"
            root.mkdir(parents=True)
            orphan = root / "orphan.png"
            kept = root / "kept.png"
            orphan.write_bytes(b"orphan")
            kept.write_bytes(b"kept")
            old_time = time.time() - 7200
            os.utime(orphan, (old_time, old_time))
            os.utime(kept, (old_time, old_time))
            ProductArchiveProduct.objects.create(
                kingdee_code="P-FILE",
                payload={"imageData": "/files/product_archive/product_images/kept.png"},
            )
            removed = cleanup_orphaned_archive_files(older_than_seconds=3600)
            self.assertEqual(removed, ["product_images/orphan.png"])
            self.assertFalse(orphan.exists())
            self.assertTrue(kept.exists())
