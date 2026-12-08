from __future__ import annotations

import http.client
import json
import threading
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings

from .api.crm_parity import crm_parity
from .crm_client import CrmProjectClientError, proxy_crm_parity_request
from .models import AppConfigurationRevision


class _FakeResponse:
    def __init__(self, body: bytes, *, status: int = 200, headers=None):
        self.body = body
        self.status = status
        self.headers = headers or {"Content-Type": "application/json"}

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def read(self):
        return self.body


class CrmParityClientTests(SimpleTestCase):
    @patch.dict("os.environ", {"AUTH_SERVICE_INTROSPECTION_SECRET": "service-secret", "CRM_INTERNAL_TIMEOUT_SECONDS": "5"})
    @patch("production_order_new_api.crm_client.urllib.request.urlopen")
    def test_opportunity_export_allows_time_for_full_visible_scope(self, urlopen):
        urlopen.return_value = _FakeResponse(b'{"items":[]}')
        for resource in ("opportunities/export",):
            with self.subTest(resource=resource):
                proxy_crm_parity_request(resource, "effective-user", method="GET")
                self.assertEqual(urlopen.call_args.kwargs["timeout"], 60)
                self.assertEqual(urlopen.call_args.args[0].get_header("Authorization"), "Bearer effective-user")
        proxy_crm_parity_request("opportunities", "effective-user", method="GET")
        self.assertEqual(urlopen.call_args.kwargs["timeout"], 5)

    @patch.dict("os.environ", {"AUTH_SERVICE_INTROSPECTION_SECRET": "service-secret"})
    @patch("production_order_new_api.crm_client.urllib.request.urlopen")
    def test_raw_request_sends_user_service_query_and_multipart_stream(self, urlopen):
        urlopen.return_value = _FakeResponse(b'{"items":[]}')
        stream = iter([b"multipart-body"])

        response = proxy_crm_parity_request(
            "shipments/S-1/attachments",
            "user-token",
            method="POST",
            query_string="mode=append",
            raw_body=stream,
            content_type="multipart/form-data; boundary=test-boundary",
            content_length="14",
            request_id="parity-upload",
        )

        self.assertEqual(response["statusCode"], 200)
        upstream_request = urlopen.call_args.args[0]
        self.assertTrue(upstream_request.full_url.endswith(
            "/integrations/production-order/parity/shipments/S-1/attachments?mode=append"
        ))
        self.assertEqual(upstream_request.method, "POST")
        self.assertIs(upstream_request.data, stream)
        self.assertEqual(upstream_request.get_header("Authorization"), "Bearer user-token")
        self.assertEqual(upstream_request.get_header("X-internal-auth-secret"), "service-secret")
        self.assertEqual(upstream_request.get_header("X-request-id"), "parity-upload")
        self.assertEqual(upstream_request.get_header("Content-type"), "multipart/form-data; boundary=test-boundary")
        self.assertEqual(upstream_request.get_header("Content-length"), "14")

    def test_real_http_receiver_gets_multipart_body_byte_for_byte(self):
        factory = RequestFactory()

        def multipart_request():
            return factory.post(
                "/crm-parity/shipments/S-1/attachments",
                data={
                    "note": "delivery",
                    "files": SimpleUploadedFile(
                        "delivery.pdf",
                        b"multipart-file-content",
                        content_type="application/pdf",
                    ),
                },
            )

        expected_body = multipart_request().body
        request = multipart_request()
        received = {}

        class Receiver(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                received["path"] = self.path
                received["contentType"] = self.headers.get("Content-Type")
                received["body"] = self.rfile.read(length)
                body = b'{"ok":true}'
                self.send_response(201)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, _format, *_args):
                return

        server = ThreadingHTTPServer(("127.0.0.1", 0), Receiver)
        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        server_thread.start()
        try:
            with patch.dict("os.environ", {
                "AUTH_SERVICE_INTROSPECTION_SECRET": "service-secret",
                "CRM_INTERNAL_URL": f"http://127.0.0.1:{server.server_port}/api/crm",
                "CRM_INTERNAL_TIMEOUT_SECONDS": "2",
            }):
                response = proxy_crm_parity_request(
                    "shipments/S-1/attachments",
                    "user-token",
                    method="POST",
                    raw_body=request,
                    content_type=request.META["CONTENT_TYPE"],
                    content_length=request.META["CONTENT_LENGTH"],
                )
        finally:
            server.shutdown()
            server.server_close()
            server_thread.join(timeout=2)

        self.assertEqual(response["statusCode"], 201)
        self.assertEqual(
            received["path"],
            "/api/crm/integrations/production-order/parity/shipments/S-1/attachments",
        )
        self.assertEqual(received["contentType"], request.META["CONTENT_TYPE"])
        self.assertEqual(received["body"], expected_body)

    @patch.dict("os.environ", {"AUTH_SERVICE_INTROSPECTION_SECRET": "service-secret"})
    @patch("production_order_new_api.crm_client.urllib.request.urlopen")
    def test_upstream_http_error_body_and_status_are_preserved(self, urlopen):
        urlopen.side_effect = urllib.error.HTTPError(
            "http://crm/api",
            409,
            "Conflict",
            {"Content-Type": "application/json"},
            BytesIO(b'{"error":"revision conflict","code":"REVISION_CONFLICT"}'),
        )

        response = proxy_crm_parity_request(
            "contracts/C-1",
            "user-token",
            method="PUT",
            raw_body=b"{}",
            content_type="application/json",
            content_length="2",
        )

        self.assertEqual(response["statusCode"], 409)
        self.assertEqual(json.loads(response["body"]), {
            "error": "revision conflict",
            "code": "REVISION_CONFLICT",
        })

    @patch.dict("os.environ", {"AUTH_SERVICE_INTROSPECTION_SECRET": "service-secret"})
    @patch("production_order_new_api.crm_client.urllib.request.urlopen")
    def test_interrupted_upstream_response_becomes_controlled_503(self, urlopen):
        response = _FakeResponse(b"")
        response.read = lambda: (_ for _ in ()).throw(
            http.client.IncompleteRead(b"partial", 20),
        )
        urlopen.return_value = response

        with self.assertRaisesRegex(CrmProjectClientError, "CRM项目服务暂不可用") as raised:
            proxy_crm_parity_request(
                "contracts",
                "user-token",
                method="GET",
            )

        self.assertEqual(raised.exception.status_code, 503)
        self.assertEqual(raised.exception.code, "CRM_SERVICE_UNAVAILABLE")


@override_settings(LOCAL_SALES_RECORDS_ENABLED=False)
class CrmParityProxyTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()

    @patch("production_order_new_api.api.crm_parity.extract_request_auth_token", return_value="effective-user-token")
    @patch("production_order_new_api.api.crm_parity.proxy_crm_parity_request")
    def test_opportunity_board_resources_are_read_only_and_forward_user_scope(self, proxy, _token):
        proxy.return_value = {"body": b'{"items":[]}', "contentType": "application/json", "statusCode": 200}
        for resource in ("opportunities", "opportunities/OPP-1", "opportunities/OPP-1/solution-products", "opportunities/export"):
            with self.subTest(resource=resource):
                proxy.reset_mock()
                response = crm_parity(self.factory.get("/crm-parity/" + resource, {"view": "board"}), resource)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(proxy.call_args.args, (resource, "effective-user-token"))
                self.assertEqual(proxy.call_args.kwargs["query_string"], "view=board")
                self.assertEqual(proxy.call_args.kwargs["method"], "GET")
                proxy.reset_mock()
                for method in ("post", "put", "patch", "delete"):
                    response = crm_parity(getattr(self.factory, method)("/crm-parity/" + resource), resource)
                    self.assertEqual(response.status_code, 405)
                    self.assertEqual(response["Allow"], "GET")
                proxy.assert_not_called()

    @patch("production_order_new_api.api.crm_parity.proxy_crm_parity_request")
    def test_removed_mall_resources_cannot_fall_through_to_opportunity_detail(self, proxy):
        for resource in (
            "opportunities/mall-amounts",
            "opportunities/solution-products",
            "opportunities/solution-products/stats",
            "opportunities/solution-products/export",
        ):
            for method in ("get", "post", "put", "patch", "delete"):
                with self.subTest(resource=resource, method=method):
                    response = crm_parity(getattr(self.factory, method)("/crm-parity/" + resource), resource)
                    self.assertEqual(response.status_code, 404)
                    self.assertEqual(json.loads(response.content)["code"], "CRM_PARITY_RESOURCE_NOT_FOUND")
        proxy.assert_not_called()

    @patch("production_order_new_api.api.crm_parity.extract_request_auth_token", return_value="user-token")
    @patch("production_order_new_api.api.crm_parity.proxy_crm_parity_request")
    def test_get_preserves_query_and_rewrites_nested_crm_urls(self, proxy, _token):
        proxy.return_value = {
            "body": json.dumps({
                "items": [{"url": "/api/crm/shipments/S-1/attachments/A-1"}],
                "previewUrl": "/api/crm/contract-pdf-previews/signed-token",
            }).encode("utf-8"),
            "contentType": "application/json; charset=utf-8",
            "statusCode": 200,
        }
        request = self.factory.get(
            "/api/production-order-new/crm-parity/customers?q=%E5%AD%A6%E6%A0%A1&page=2",
            HTTP_X_REQUEST_ID="parity-list",
        )

        response = crm_parity(request, "customers")

        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content.decode("utf-8"))
        self.assertEqual(
            payload["items"][0]["url"],
            "/api/production-order-new/crm-parity/shipments/S-1/attachments/A-1",
        )
        self.assertEqual(
            payload["previewUrl"],
            "/api/production-order-new/crm-parity/contract-pdf-previews/signed-token",
        )
        proxy.assert_called_once_with(
            "customers",
            "user-token",
            method="GET",
            query_string="q=%E5%AD%A6%E6%A0%A1&page=2",
            raw_body=None,
            content_type="",
            content_length="",
            request_id="parity-list",
        )

    @patch("production_order_new_api.api.crm_parity.extract_request_auth_token", return_value="crm-user-token")
    @patch("production_order_new_api.api.crm_parity.proxy_crm_parity_request")
    def test_current_permission_is_forwarded_to_crm_without_local_role_projection(self, proxy, _token):
        proxy.return_value = {
            "body": b'{"permission":"crm_user","isAdmin":false}',
            "contentType": "application/json",
            "statusCode": 200,
        }
        request = self.factory.get(
            "/api/production-order-new/crm-parity/permissions/current",
        )
        request.auth_token_claims = {"businessRoles": ["manager"]}

        response = crm_parity(request, "permissions/current")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.content), {
            "permission": "crm_user",
            "isAdmin": False,
        })
        proxy.assert_called_once_with(
            "permissions/current",
            "crm-user-token",
            method="GET",
            query_string="",
            raw_body=None,
            content_type="",
            content_length="",
            request_id="",
        )

    @patch("production_order_new_api.api.crm_parity.proxy_crm_parity_request")
    def test_local_contract_attachment_upload_never_falls_back_to_crm(self, proxy):
        request = self.factory.post(
            "/api/production-order-new/crm-parity/opportunities/contract-attachments/upload",
            data={
                "opportunityId": "OPP-1",
                "files": SimpleUploadedFile("contract.pdf", b"pdf-content", content_type="application/pdf"),
            },
        )
        response = crm_parity(request, "opportunities/contract-attachments/upload")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            json.loads(response.content)["code"],
            "SALES_RECORD_SCHEMA_UNAVAILABLE",
        )
        proxy.assert_not_called()

    @patch("production_order_new_api.api.crm_parity.extract_request_auth_token", return_value="user-token")
    @patch("production_order_new_api.api.crm_parity.proxy_crm_parity_request")
    def test_binary_response_preserves_download_headers(self, proxy, _token):
        proxy.return_value = {
            "body": b"binary-pdf",
            "contentType": "application/pdf",
            "contentDisposition": "inline; filename=preview.pdf",
            "cacheControl": "private, no-store",
            "xContentTypeOptions": "nosniff",
            "statusCode": 200,
        }
        request = self.factory.get(
            "/api/production-order-new/crm-parity/products/P-1/image?download=1",
        )

        response = crm_parity(request, "products/P-1/image")

        self.assertEqual(response.content, b"binary-pdf")
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertEqual(response["Content-Disposition"], "inline; filename=preview.pdf")
        self.assertEqual(response["Cache-Control"], "private, no-store")
        self.assertEqual(response["Content-Length"], str(len(b"binary-pdf")))

    @patch("production_order_new_api.api.crm_parity.proxy_crm_parity_request")
    def test_unknown_paths_and_unlisted_methods_never_reach_crm(self, proxy):
        unknown = crm_parity(self.factory.get("/crm-parity/state"), "state")
        traversal = crm_parity(self.factory.get("/crm-parity/contracts/../state"), "contracts/../state")
        leading_slash = crm_parity(self.factory.get("/crm-parity/contracts"), "/contracts")
        trailing_slash = crm_parity(self.factory.get("/crm-parity/contracts/"), "contracts/")
        wrong_method = crm_parity(self.factory.delete("/crm-parity/contracts"), "contracts")

        self.assertEqual(unknown.status_code, 404)
        self.assertEqual(traversal.status_code, 404)
        self.assertEqual(leading_slash.status_code, 404)
        self.assertEqual(trailing_slash.status_code, 404)
        self.assertEqual(wrong_method.status_code, 405)
        self.assertEqual(wrong_method["Allow"], "GET, POST")
        proxy.assert_not_called()

    @patch("production_order_new_api.api.crm_parity.proxy_crm_parity_request")
    def test_write_rejects_unexpected_content_type(self, proxy):
        request = self.factory.post(
            "/crm-parity/contracts",
            data="contract=1",
            content_type="application/x-www-form-urlencoded",
        )

        response = crm_parity(request, "contracts")

        self.assertEqual(response.status_code, 415)
        proxy.assert_not_called()


@override_settings(LOCAL_SALES_RECORDS_ENABLED=True)
class CrmParityLocalSalesCutoverTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        AppConfigurationRevision.objects.filter(key="sales-record-cutover-ready").delete()

    @patch("production_order_new_api.api.crm_parity.proxy_crm_parity_request")
    def test_enabled_without_cutover_marker_returns_local_schema_unavailable(self, proxy):
        response = crm_parity(self.factory.get("/crm-parity/contracts"), "contracts")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            json.loads(response.content)["code"],
            "SALES_RECORD_SCHEMA_UNAVAILABLE",
        )
        proxy.assert_not_called()

    @patch("production_order_new_api.api.crm_parity.proxy_crm_parity_request")
    def test_enabled_with_cutover_marker_uses_local_database(self, proxy):
        AppConfigurationRevision.objects.get_or_create(key="sales-record-cutover-ready")

        response = crm_parity(self.factory.get("/crm-parity/contracts"), "contracts")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.content)["items"], [])
        proxy.assert_not_called()

    @override_settings(LOCAL_SALES_RECORDS_ENABLED=False)
    @patch("production_order_new_api.api.crm_parity.proxy_crm_parity_request")
    def test_disabled_with_cutover_marker_does_not_fall_back_to_crm(self, proxy):
        AppConfigurationRevision.objects.get_or_create(key="sales-record-cutover-ready")

        response = crm_parity(self.factory.get("/crm-parity/contracts"), "contracts")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            json.loads(response.content)["code"],
            "SALES_RECORD_SCHEMA_UNAVAILABLE",
        )
        proxy.assert_not_called()

    @patch("production_order_new_api.api.crm_parity.extract_request_auth_token", return_value="user-token")
    @patch("production_order_new_api.api.crm_parity.proxy_crm_parity_request")
    def test_crm_reference_resource_stays_upstream_after_cutover(self, proxy, _token):
        AppConfigurationRevision.objects.get_or_create(key="sales-record-cutover-ready")
        proxy.return_value = {
            "body": b'{"items":[{"id":"CRM-CUSTOMER"}]}',
            "contentType": "application/json",
            "statusCode": 200,
        }

        response = crm_parity(self.factory.get("/crm-parity/customers"), "customers")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.content)["items"][0]["id"], "CRM-CUSTOMER")
        proxy.assert_called_once()
