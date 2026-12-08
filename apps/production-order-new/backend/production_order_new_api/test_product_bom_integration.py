from unittest.mock import patch

from django.test import TestCase

from .product_archive_client import _fetch_product_boms_via_public_api, fetch_product_boms


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def read(self):
        return self.payload


class ProductBomIntegrationTests(TestCase):
    @patch.dict(
        "os.environ",
        {
            "AUTH_SERVICE_INTROSPECTION_SECRET": "production-order-secret",
            "PRODUCT_ARCHIVE_BOM_URL": "http://product-archive-backend:8000/api/internal/product-catalog/boms/",
        },
    )
    @patch("production_order_new_api.product_archive_client.urllib.request.urlopen")
    def test_bom_client_sends_batch_identity_and_service_credentials(self, urlopen):
        urlopen.return_value = FakeResponse(b'{"ok":true,"items":[],"total":0}')

        fetch_product_boms(
            {"productIds": "12,15", "kingdeeCodes": "KD-1,KD-2"},
            request_id="bom-request",
        )

        request = urlopen.call_args.args[0]
        self.assertIn("productIds=12%2C15", request.full_url)
        self.assertIn("kingdeeCodes=KD-1%2CKD-2", request.full_url)
        self.assertEqual(request.get_header("X-internal-service"), "production-order-new-backend")
        self.assertEqual(request.get_header("X-internal-auth-secret"), "production-order-secret")
        self.assertEqual(request.get_header("X-request-id"), "bom-request")

    @patch.dict(
        "os.environ",
        {
            "AUTH_SERVICE_INTROSPECTION_SECRET": "production-order-secret",
            "PRODUCT_ARCHIVE_API_URL": "http://product-archive-backend:8000/api/product-archive",
        },
    )
    @patch("production_order_new_api.product_archive_client.urllib.request.urlopen")
    def test_existing_product_archive_api_fallback_resolves_code_and_reads_tree(self, urlopen):
        urlopen.side_effect = [
            FakeResponse(b'{"ok":true,"items":[{"id":55,"kingdeeCode":"KD-1"}]}'),
            FakeResponse('{"ok":true,"product":{"id":55,"kingdeeCode":"KD-1","name":"整机"},"item":{"nodeCount":1,"treeRows":[{"id":31,"materialCode":"MAT-1","children":[]}]}}'.encode("utf-8")),
        ]

        payload = _fetch_product_boms_via_public_api(
            {"kingdeeCodes": "KD-1"},
            "browser-token",
            request_id="fallback-request",
        )

        self.assertEqual(payload["items"][0]["product"]["id"], 55)
        self.assertEqual(payload["items"][0]["bom"]["treeRows"][0]["materialCode"], "MAT-1")
        public_request = urlopen.call_args_list[1].args[0]
        self.assertIn("standard-bom/?productId=55", public_request.full_url)
        self.assertEqual(public_request.get_header("Authorization"), "Bearer browser-token")

    @patch.dict(
        "os.environ",
        {"PRODUCT_ARCHIVE_API_URL": "http://product-archive-backend:8000/api/product-archive"},
    )
    @patch("production_order_new_api.product_archive_client.urllib.request.urlopen")
    def test_existing_product_archive_api_fallback_accepts_legacy_string_id(self, urlopen):
        urlopen.return_value = FakeResponse(
            '{"ok":true,"product":{"id":55,"kingdeeCode":"9.1.12.0176","name":"电子讲台"},"item":{"nodeCount":1,"treeRows":[]}}'.encode("utf-8")
        )

        payload = _fetch_product_boms_via_public_api(
            {
                "productIds": "55",
                "kingdeeCodes": "9.1.12.0176",
                "unresolvedKingdeeCodes": "",
            },
            "browser-token",
        )

        self.assertEqual(payload["items"][0]["product"]["id"], 55)
        self.assertIn("standard-bom/?productId=55", urlopen.call_args.args[0].full_url)

    @patch("platform_auth.middleware.introspect_auth_token")
    @patch("production_order_new_api.api.product_catalog.fetch_product_boms")
    def test_http_proxy_returns_product_archive_bom_tree(self, fetch_boms, introspect):
        introspect.return_value = {
            "userId": "production-user",
            "actorUserId": "production-user",
            "name": "生产用户",
            "claims": {"sub": "production-user"},
        }
        fetch_boms.return_value = {
            "ok": True,
            "source": "product-archive",
            "items": [{
                "product": {"id": 12, "kingdeeCode": "KD-1", "name": "整机"},
                "bom": {
                    "nodeCount": 1,
                    "treeRows": [{"id": 31, "materialCode": "MAT-1", "children": []}],
                },
            }],
            "total": 1,
        }

        response = self.client.get(
            "/api/production-order-new/product-catalog/boms",
            {"productIds": "12", "kingdeeCodes": "KD-1"},
            HTTP_AUTHORIZATION="Bearer browser-token",
            HTTP_X_REQUEST_ID="browser-bom-request",
        )

        self.assertEqual(response.status_code, 200, response.content.decode("utf-8"))
        self.assertEqual(response.json()["items"][0]["bom"]["treeRows"][0]["materialCode"], "MAT-1")
        self.assertEqual(fetch_boms.call_args.args[0], {
            "productIds": "12",
            "kingdeeCodes": "KD-1",
            "unresolvedKingdeeCodes": "",
        })
        self.assertEqual(fetch_boms.call_args.args[1], "browser-token")
        self.assertEqual(fetch_boms.call_args.kwargs["request_id"], "browser-bom-request")
