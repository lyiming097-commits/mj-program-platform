import json
import os
import time
import urllib.error
from unittest.mock import patch

from django.test import SimpleTestCase
from django.utils import timezone

from ..bom import product_archive_client as client_module
from ..bom.product_archive_client import ProductArchiveClient, ProductArchiveClientError


class FakeResponse:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def read(self):
        return self.body

    def close(self):
        return None


class ProductArchiveClientTests(SimpleTestCase):
    def setUp(self):
        client_module._CACHE.clear()
        self.env = patch.dict(
            os.environ,
            {
                "PRODUCT_ARCHIVE_INTERNAL_URL": "http://product-archive.test/api/internal/product-catalog",
                "AUTH_SERVICE_INTROSPECTION_SECRET": "test-secret",
                "SERVICE_NAME": "procurement-management-backend",
            },
        )
        self.env.start()
        self.addCleanup(self.env.stop)
        self.addCleanup(client_module._CACHE.clear)

    def _payload(self, *, ok=True):
        return json.dumps({"ok": ok, "items": [], "total": 0}).encode("utf-8")

    def _make_stale(self, path="products/", params=None):
        key = client_module._cache_key(path, params or {})
        client_module._CACHE[key] = (
            time.monotonic() - 1,
            time.monotonic() - 0.5,
            {"ok": True, "items": [{"id": 1}], "total": 1},
        )

    @patch("procurement_management_api.bom.product_archive_client.urllib.request.urlopen")
    def test_internal_headers_are_sent_and_fresh_response_is_cached(self, urlopen):
        urlopen.return_value = FakeResponse(self._payload())
        client = ProductArchiveClient()

        first = client.list_products({"q": "整机"})
        second = client.list_products({"q": "整机"})

        self.assertEqual(first.cache_status, "fresh")
        self.assertEqual(second.cache_status, "fresh")
        self.assertEqual(urlopen.call_count, 1)
        request = urlopen.call_args.args[0]
        timeout = urlopen.call_args.kwargs["timeout"]
        self.assertEqual(request.get_header("X-internal-service"), "procurement-management-backend")
        self.assertEqual(request.get_header("X-internal-auth-secret"), "test-secret")
        self.assertTrue(request.get_header("X-request-id"))
        self.assertEqual(timeout, 5.0)
        self.assertIn("q=%E6%95%B4%E6%9C%BA", request.full_url)

    @patch("procurement_management_api.bom.product_archive_client.urllib.request.urlopen")
    def test_timeout_uses_stale_cache_for_read_only_display(self, urlopen):
        self._make_stale()
        urlopen.side_effect = urllib.error.URLError("archive unavailable")

        result = ProductArchiveClient().list_products()

        self.assertEqual(result.cache_status, "stale")
        self.assertTrue(result.stale)
        self.assertEqual(result.payload["items"][0]["id"], 1)

    @patch("procurement_management_api.bom.product_archive_client.urllib.request.urlopen")
    def test_forbidden_does_not_fall_back_to_stale_cache(self, urlopen):
        self._make_stale()
        urlopen.side_effect = urllib.error.HTTPError(
            "http://product-archive.test/api/internal/product-catalog/products/",
            403,
            "forbidden",
            {},
            FakeResponse(b'{"error":"service denied"}'),
        )

        with self.assertRaises(ProductArchiveClientError) as raised:
            ProductArchiveClient().list_products()

        self.assertEqual(raised.exception.code, "PRODUCT_ARCHIVE_FORBIDDEN")
        self.assertEqual(raised.exception.status, 403)
        self.assertIn("service denied", str(raised.exception))

    @patch("procurement_management_api.bom.product_archive_client.urllib.request.urlopen")
    def test_invalid_json_is_a_contract_error_and_does_not_use_stale_cache(self, urlopen):
        self._make_stale()
        urlopen.return_value = FakeResponse(b"not-json")

        with self.assertRaises(ProductArchiveClientError) as raised:
            ProductArchiveClient().list_products()

        self.assertEqual(raised.exception.code, "PRODUCT_ARCHIVE_INVALID_RESPONSE")

    @patch("procurement_management_api.bom.product_archive_client.urllib.request.urlopen")
    def test_invalid_business_response_is_a_contract_error(self, urlopen):
        urlopen.return_value = FakeResponse(self._payload(ok=False))

        with self.assertRaises(ProductArchiveClientError) as raised:
            ProductArchiveClient().list_products()

        self.assertEqual(raised.exception.code, "PRODUCT_ARCHIVE_INVALID_RESPONSE")

    @patch("procurement_management_api.bom.product_archive_client.urllib.request.urlopen")
    def test_invalid_product_and_bom_shapes_are_contract_errors(self, urlopen):
        invalid_responses = (
            ("products/", {"ok": True, "total": 1}),
            ("products/", {"ok": True, "items": [{"kingdeeCode": "P-1"}]}),
            ("boms/", {"ok": True, "items": [{"product": {"id": 1}, "bom": {"revision": "r1"}}]}),
            ("boms/", {"ok": True, "items": [{"product": 1, "bom": None}]}),
        )
        client = ProductArchiveClient()
        for path, payload in invalid_responses:
            with self.subTest(path=path, payload=payload):
                urlopen.return_value = FakeResponse(json.dumps(payload).encode("utf-8"))
                with self.assertRaises(ProductArchiveClientError) as raised:
                    if path == "products/":
                        client.list_products({"shape": str(len(payload.get("items", [])))})
                    else:
                        client.get_boms(product_ids=[len(payload.get("items", [])) + 1])
                self.assertEqual(raised.exception.code, "PRODUCT_ARCHIVE_INVALID_RESPONSE")
        self.assertEqual(len(client_module._CACHE), 0)

    def test_bom_lookup_requires_a_product_identity(self):
        with self.assertRaises(ProductArchiveClientError) as raised:
            ProductArchiveClient().get_boms()

        self.assertEqual(raised.exception.code, "PRODUCT_IDENTITY_REQUIRED")
        self.assertEqual(raised.exception.status, 400)

    @patch("procurement_management_api.bom.product_archive_client.urllib.request.urlopen")
    def test_material_reads_bypass_fresh_cache_and_never_store_sync_payloads(self, urlopen):
        payload = {"ok": True, "items": [], "syncUntil": timezone.now().isoformat(), "nextCursor": None}
        key = client_module._cache_key("materials/", {})
        client_module._CACHE[key] = (time.monotonic() + 60, time.monotonic() + 120, {**payload, "cached": True})
        urlopen.return_value = FakeResponse(json.dumps(payload).encode())
        for _ in range(2):
            self.assertEqual(ProductArchiveClient().get_materials().payload, payload)
        self.assertEqual(urlopen.call_count, 2)
        self.assertTrue(client_module._CACHE[key][2]["cached"])

    @patch("procurement_management_api.bom.product_archive_client.urllib.request.urlopen")
    def test_material_source_failure_never_uses_stale_or_fresh_cache(self, urlopen):
        key = client_module._cache_key("materials/", {})
        errors = (
            urllib.error.URLError("timeout"),
            urllib.error.HTTPError("http://product-archive.test/materials/", 403, "denied", {}, FakeResponse(b'{}')),
        )
        for deadline in (-60, 60):
            client_module._CACHE[key] = (time.monotonic() + deadline, time.monotonic() + deadline, {"ok": True, "items": []})
            for error in errors:
                with self.subTest(deadline=deadline, error=type(error).__name__):
                    urlopen.side_effect = error
                    with self.assertRaises(ProductArchiveClientError):
                        ProductArchiveClient().get_materials()

    @patch("procurement_management_api.bom.product_archive_client.urllib.request.urlopen")
    def test_bom_commit_lookup_rejects_cached_response_on_timeout(self, urlopen):
        key = client_module._cache_key("boms/", {"kingdeeCodes": "P-1"})
        client_module._CACHE[key] = (time.monotonic() + 60, time.monotonic() + 120, {"ok": True, "items": []})
        urlopen.side_effect = urllib.error.URLError("timeout")
        with self.assertRaises(ProductArchiveClientError):
            ProductArchiveClient().get_boms(kingdee_codes=["P-1"], fresh_only=True)
