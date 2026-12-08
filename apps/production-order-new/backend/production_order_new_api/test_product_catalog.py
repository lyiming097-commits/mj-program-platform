from unittest.mock import patch

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase

from .product_archive_client import (
    ProductArchiveClientError,
    _normalize_catalog_item,
    fetch_product_catalog,
    fetch_product_image,
)


class BinaryResponse:
    def __init__(self, payload=b"image", *, content_type="image/jpeg", content_length=None):
        self.payload = payload
        self.headers = {
            "Content-Type": content_type,
            "Content-Length": str(len(payload) if content_length is None else content_length),
        }
        self.read_limit = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def read(self, limit=None):
        self.read_limit = limit
        return self.payload if limit is None else self.payload[:limit]


class ProductCatalogClientTests(SimpleTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()

    def tearDown(self):
        cache.clear()
        super().tearDown()

    def test_catalog_distinguishes_missing_and_zero_salesperson_prices(self):
        base = {"id": 41, "label": "测试产品", "is_active": True}

        self.assertIsNone(_normalize_catalog_item(base)["salespersonPrice"])
        self.assertEqual(
            _normalize_catalog_item({**base, "salesperson_price": 0})["salespersonPrice"],
            0,
        )

    @patch.dict(
        "os.environ",
        {"PRODUCT_ARCHIVE_CATALOG_URL": "http://product-archive-backend:8000/api/internal/product-catalog/"},
    )
    @patch("production_order_new_api.product_archive_client._fetch_product_archive_payload")
    def test_catalog_preserves_raw_fields_and_adds_standard_contract(self, fetch_payload):
        fetch_payload.return_value = {
            "ok": True,
            "source": "product-archive",
            "items": [{
                "id": 41,
                "kingdeeCode": "KD-041",
                "label": "智慧讲台",
                "product_brand": "迈杰",
                "product_model": "MJ-41",
                "abbr": "讲台",
                "product_domain": "自制设备",
                "category_a": "教学设备",
                "category_b": "讲台",
                "quantity_unit": "台",
                "unit_price": "1280.50",
                "salesperson_price": "1580.75",
                "is_active": True,
                "product_images": ["http://internal.invalid/image"],
            }],
            "total": 1,
            "page": 1,
            "pageSize": 12,
            "categoriesA": ["教学设备"],
            "categoriesB": ["讲台"],
            "categories": [{"product_domain": "自制设备"}],
        }

        payload = fetch_product_catalog({
            "q": "讲台",
            "categoryA": "教学设备",
            "page": 1,
            "pageSize": 12,
            "excludeEliminated": "true",
        }, request_id="catalog-request")

        item = payload["items"][0]
        self.assertEqual(item["productId"], 41)
        self.assertEqual(item["kingdeeCode"], "KD-041")
        self.assertEqual(item["label"], "智慧讲台")
        self.assertEqual(item["brand"], "迈杰")
        self.assertEqual(item["model"], "MJ-41")
        self.assertEqual(item["abbr"], "讲台")
        self.assertEqual(item["productDomain"], "自制设备")
        self.assertEqual(item["categoryA"], "教学设备")
        self.assertEqual(item["categoryB"], "讲台")
        self.assertEqual(item["quantityUnit"], "台")
        self.assertEqual(item["unitPrice"], 1280.5)
        self.assertEqual(item["salespersonPrice"], 1580.75)
        self.assertFalse(item["isEliminated"])
        self.assertEqual(item["lifecycle"], "成熟产品")
        self.assertEqual(
            item["productThumb"],
            "/api/production-order-new/product-catalog/41/image?variant=thumbnail",
        )
        self.assertEqual(item["product_model"], "MJ-41")
        self.assertEqual(item["product_images"], ["http://internal.invalid/image"])
        self.assertEqual(payload["productDomains"], ["自制设备"])
        self.assertEqual(
            fetch_payload.call_args.args[0],
            "http://product-archive-backend:8000/api/internal/product-catalog/products",
        )
        self.assertEqual(fetch_payload.call_args.kwargs["request_id"], "catalog-request")

    @patch("production_order_new_api.product_archive_client._fetch_product_archive_payload")
    def test_advanced_filters_are_applied_before_local_pagination(self, fetch_payload):
        fetch_payload.return_value = {
            "ok": True,
            "source": "product-archive",
            "items": [
                {
                    "id": 1,
                    "kingdeeCode": "KD-LECTERN-01",
                    "label": "智慧讲台 A",
                    "product_model": "MJ-X",
                    "product_domain": "自制设备",
                    "category_a": "教学设备",
                    "category_b": "讲台",
                    "quantity_unit": "台",
                    "is_active": True,
                },
                {
                    "id": 2,
                    "kingdeeCode": "KD-LECTERN-02",
                    "label": "智慧讲台 B",
                    "product_model": "MJ-X Plus",
                    "product_domain": "自制设备",
                    "category_a": "教学设备",
                    "category_b": "讲台",
                    "quantity_unit": "台",
                    "is_active": True,
                },
                {
                    "id": 3,
                    "kingdeeCode": "KD-CABLE-01",
                    "label": "六类线",
                    "product_model": "CAT6",
                    "product_domain": "线材",
                    "category_a": "综合布线",
                    "category_b": "网线",
                    "quantity_unit": "箱",
                    "is_active": True,
                },
            ],
            "total": 3,
            "page": 1,
            "pageSize": 200,
            "categories": [
                {"product_domain": "自制设备"},
                {"product_domain": "线材"},
            ],
        }

        payload = fetch_product_catalog({
            "productDomain": "自制设备",
            "name": "智慧讲台",
            "model": "MJ-X",
            "kingdeeCode": "KD-LECTERN",
            "lifecycle": "成熟产品",
            "categoryA": "教学设备",
            "categoryB": "讲台",
            "page": 2,
            "pageSize": 1,
            "excludeEliminated": "true",
        })

        self.assertEqual(payload["total"], 2)
        self.assertEqual(payload["page"], 2)
        self.assertEqual([item["productId"] for item in payload["items"]], [2])
        self.assertEqual(payload["categoriesA"], ["教学设备"])
        self.assertEqual(payload["categoriesB"], ["讲台"])
        self.assertEqual(payload["productDomains"], ["自制设备", "线材"])
        self.assertEqual(fetch_payload.call_args.args[1], {
            "q": "",
            "excludeEliminated": "true",
            "page": 1,
            "pageSize": 200,
        })

    @patch("production_order_new_api.product_archive_client._fetch_product_archive_payload")
    def test_advanced_filters_with_same_query_share_short_lived_snapshot(self, fetch_payload):
        fetch_payload.return_value = {
            "ok": True,
            "items": [
                {
                    "id": 11,
                    "kingdeeCode": "KD-LECTERN-11",
                    "label": "智慧讲台",
                    "product_model": "MJ-X",
                    "product_domain": "自制设备",
                    "is_active": True,
                },
                {
                    "id": 12,
                    "kingdeeCode": "KD-CABLE-12",
                    "label": "六类线",
                    "product_model": "CAT6",
                    "product_domain": "线材",
                    "is_active": True,
                },
            ],
            "total": 2,
            "page": 1,
            "pageSize": 200,
        }

        by_name = fetch_product_catalog({
            "q": "教学",
            "name": "讲台",
            "excludeEliminated": "true",
        })
        by_details = fetch_product_catalog({
            "q": "教学",
            "model": "MJ-X",
            "kingdeeCode": "LECTERN",
            "productDomain": "自制设备",
            "excludeEliminated": "true",
        })

        self.assertEqual([item["productId"] for item in by_name["items"]], [11])
        self.assertEqual([item["productId"] for item in by_details["items"]], [11])
        self.assertEqual(fetch_payload.call_count, 1)

    @patch("production_order_new_api.product_archive_client._fetch_product_archive_payload")
    def test_catalog_normalizes_invalid_optional_metadata(self, fetch_payload):
        fetch_payload.return_value = {
            "ok": True,
            "items": [{"id": 21, "label": "控制器"}],
            "total": "invalid",
            "page": "invalid",
            "pageSize": None,
            "categoriesA": None,
            "categoriesB": {"unexpected": "shape"},
        }

        payload = fetch_product_catalog({"page": 1, "pageSize": 20})

        self.assertEqual(payload["total"], 1)
        self.assertEqual(payload["page"], 1)
        self.assertEqual(payload["pageSize"], 20)
        self.assertEqual(payload["categoriesA"], [])
        self.assertEqual(payload["categoriesB"], [])

    @patch("production_order_new_api.product_archive_client._fetch_product_archive_payload")
    def test_fast_catalog_path_defensively_excludes_eliminated_status_aliases(self, fetch_payload):
        fetch_payload.return_value = {
            "ok": True,
            "items": [
                {"id": 31, "label": "状态淘汰", "status": "淘汰产品", "isEliminated": False},
                {"id": 32, "label": "标签下架", "statusLabel": "已下架", "is_active": True},
                {"id": 33, "label": "生命周期停产", "lifecycle": "停产", "is_active": True},
                {"id": 34, "label": "上游停用", "is_active": False},
                {"id": 35, "label": "仍可选择", "status": "拟淘汰", "lifecycle": "拟淘汰", "is_active": True},
            ],
            "total": 5,
            "page": 1,
            "pageSize": 20,
        }

        payload = fetch_product_catalog({"page": 1, "pageSize": 20})

        self.assertEqual(payload["total"], 1)
        self.assertEqual([item["productId"] for item in payload["items"]], [35])
        self.assertFalse(payload["items"][0]["isEliminated"])

    @patch("production_order_new_api.product_archive_client._fetch_product_archive_payload")
    def test_advanced_catalog_path_excludes_eliminated_items_before_filtering(self, fetch_payload):
        fetch_payload.return_value = {
            "ok": True,
            "items": [
                {
                    "id": 41,
                    "label": "智慧讲台（淘汰）",
                    "product_model": "MJ-X",
                    "status_label": "淘汰",
                    "is_active": True,
                },
                {
                    "id": 42,
                    "label": "智慧讲台",
                    "product_model": "MJ-X",
                    "status": "成熟产品",
                    "is_active": True,
                },
            ],
            "total": 2,
            "page": 1,
            "pageSize": 200,
        }

        payload = fetch_product_catalog({
            "name": "智慧讲台",
            "model": "MJ-X",
            "excludeEliminated": "true",
        })

        self.assertEqual(payload["total"], 1)
        self.assertEqual([item["productId"] for item in payload["items"]], [42])

    @patch.dict(
        "os.environ",
        {
            "AUTH_SERVICE_INTROSPECTION_SECRET": "production-order-secret",
            "PRODUCT_ARCHIVE_CATALOG_URL": "http://product-archive-backend:8000/api/internal/product-catalog/products/",
            "PRODUCT_ARCHIVE_IMAGE_MAX_BYTES": "65536",
        },
    )
    @patch("production_order_new_api.product_archive_client.urllib.request.urlopen")
    def test_image_client_uses_internal_credentials_and_bounded_read(self, urlopen):
        upstream = BinaryResponse(b"jpeg-bytes", content_type="image/jpeg; charset=binary")
        urlopen.return_value = upstream

        raw, content_type = fetch_product_image(41, "preview", request_id="image-request")

        self.assertEqual(raw, b"jpeg-bytes")
        self.assertEqual(content_type, "image/jpeg")
        self.assertEqual(upstream.read_limit, 65537)
        request = urlopen.call_args.args[0]
        self.assertEqual(
            request.full_url,
            "http://product-archive-backend:8000/api/internal/product-catalog/products/41/image/?variant=preview",
        )
        self.assertEqual(request.get_header("X-internal-service"), "production-order-new-backend")
        self.assertEqual(request.get_header("X-internal-auth-secret"), "production-order-secret")
        self.assertEqual(request.get_header("X-request-id"), "image-request")

    @patch.dict(
        "os.environ",
        {
            "AUTH_SERVICE_INTROSPECTION_SECRET": "production-order-secret",
            "PRODUCT_ARCHIVE_CATALOG_URL": "http://product-archive-backend:8000/api/internal/product-catalog/products/",
            "PRODUCT_ARCHIVE_IMAGE_MAX_BYTES": "65536",
        },
    )
    @patch("production_order_new_api.product_archive_client.urllib.request.urlopen")
    def test_image_client_rejects_oversized_upstream_content(self, urlopen):
        urlopen.return_value = BinaryResponse(b"", content_length=65537)

        with self.assertRaises(ProductArchiveClientError) as caught:
            fetch_product_image(41)

        self.assertEqual(caught.exception.status_code, 502)
        self.assertEqual(caught.exception.code, "PRODUCT_ARCHIVE_IMAGE_TOO_LARGE")

    @patch.dict(
        "os.environ",
        {
            "AUTH_SERVICE_INTROSPECTION_SECRET": "production-order-secret",
            "PRODUCT_ARCHIVE_IMAGE_MAX_BYTES": "65536",
        },
    )
    @patch("production_order_new_api.product_archive_client.urllib.request.urlopen")
    def test_image_client_rejects_invalid_content_type_before_reading_body(self, urlopen):
        upstream = BinaryResponse(b"<html>not an image</html>", content_type="text/html")
        urlopen.return_value = upstream

        with self.assertRaises(ProductArchiveClientError) as caught:
            fetch_product_image(41)

        self.assertEqual(caught.exception.status_code, 502)
        self.assertEqual(caught.exception.code, "PRODUCT_ARCHIVE_IMAGE_INVALID_CONTENT_TYPE")
        self.assertIsNone(upstream.read_limit)


class ProductCatalogApiTests(TestCase):
    introspection = {
        "userId": "catalog-user",
        "actorUserId": "catalog-user",
        "name": "产品目录用户",
        "actorName": "产品目录用户",
        "claims": {"sub": "catalog-user"},
    }

    @patch("platform_auth.middleware.introspect_auth_token")
    @patch("production_order_new_api.api.product_catalog.fetch_product_catalog")
    def test_http_catalog_forwards_all_supported_filters(self, fetch_catalog, introspect):
        introspect.return_value = self.introspection
        fetch_catalog.return_value = {
            "ok": True,
            "items": [],
            "total": 0,
            "page": 2,
            "pageSize": 12,
            "categoriesA": [],
            "categoriesB": [],
            "productDomains": [],
        }

        response = self.client.get(
            "/api/production-order-new/product-catalog",
            {
                "q": "讲台",
                "productDomain": "自制设备",
                "name": "智慧",
                "model": "MJ-X",
                "kingdeeCode": "KD-01",
                "lifecycle": "成熟产品",
                "categoryA": "教学设备",
                "categoryB": "讲台",
                "page": 2,
                "pageSize": 12,
            },
            HTTP_AUTHORIZATION="Bearer catalog-token",
            HTTP_X_REQUEST_ID="catalog-http-request",
        )

        self.assertEqual(response.status_code, 200, response.content.decode("utf-8"))
        self.assertEqual(fetch_catalog.call_args.args[0], {
            "q": "讲台",
            "productDomain": "自制设备",
            "name": "智慧",
            "model": "MJ-X",
            "kingdeeCode": "KD-01",
            "lifecycle": "成熟产品",
            "categoryA": "教学设备",
            "categoryB": "讲台",
            "page": 2,
            "pageSize": 12,
            "excludeEliminated": "true",
        })
        self.assertEqual(fetch_catalog.call_args.kwargs["request_id"], "catalog-http-request")

    @patch("platform_auth.middleware.introspect_auth_token")
    @patch("production_order_new_api.api.product_catalog.fetch_product_image")
    def test_http_image_proxy_returns_bounded_image_headers(self, fetch_image, introspect):
        introspect.return_value = self.introspection
        fetch_image.return_value = (b"jpeg-image", "image/jpeg")

        response = self.client.get(
            "/api/production-order-new/product-catalog/41/image",
            {"variant": "preview"},
            HTTP_AUTHORIZATION="Bearer catalog-token",
            HTTP_X_REQUEST_ID="catalog-image-request",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"jpeg-image")
        self.assertEqual(response["Content-Type"], "image/jpeg")
        self.assertEqual(response["Content-Length"], "10")
        self.assertEqual(response["Cache-Control"], "private, max-age=3600")
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        fetch_image.assert_called_once_with(41, "preview", request_id="catalog-image-request")

    @patch("platform_auth.middleware.introspect_auth_token")
    @patch("production_order_new_api.api.product_catalog.fetch_product_image")
    def test_http_image_proxy_rejects_unknown_variant(self, fetch_image, introspect):
        introspect.return_value = self.introspection

        response = self.client.get(
            "/api/production-order-new/product-catalog/41/image",
            {"variant": "original"},
            HTTP_AUTHORIZATION="Bearer catalog-token",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "INVALID_PRODUCT_IMAGE_VARIANT")
        fetch_image.assert_not_called()
