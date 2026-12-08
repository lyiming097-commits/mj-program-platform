import json
from email.message import Message
from io import BytesIO
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, TestCase, override_settings

from .dev_management_source import DevManagementRequirementError, request_requirement_image, request_requirement_json
from .views_product_requirements import (
    product_requirement_attachment_image,
    product_requirement_detail,
    product_requirement_form_options,
    product_requirement_resubmit,
    product_requirement_status_records,
    product_requirements,
)
from .views_feedback import product_feedback_title_sequence


class ProductRequirementProxyTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()

    @staticmethod
    def data(response):
        return json.loads(response.content.decode("utf-8"))

    def request(self, method, path, payload=None):
        factory_method = getattr(self.factory, method.lower())
        if method.lower() == "get":
            request = factory_method(path, data=payload or {})
        else:
            request = factory_method(
                path,
                data=json.dumps(payload or {}),
                content_type="application/json",
            )
        request.auth_user_id = "mall-user"
        request.auth_user_name = "商城用户"
        return request

    @patch("maijie_mall_api.views_product_requirements.request_requirement_json")
    def test_create_moves_idempotency_key_to_internal_header(self, source_request):
        source_request.return_value = {"requirementId": 31, "stage": "待审核"}
        response = product_requirements(self.request("post", "/product-requirements", {
            "idempotencyKey": "request-31",
            "sourceId": "product-card:commodity:9",
            "productArchiveId": 88,
            "title": "关于商品的问题-260917-01",
            "requirementType": "产品优化",
            "priority": "P2",
            "devYear": 2026,
            "devMonth": "9月",
            "ownerUserId": "owner-1",
            "owner": "负责人甲",
            "description": "问题描述",
            "expectedOutcome": "预期结果",
        }))

        self.assertEqual(response.status_code, 201)
        self.assertEqual(self.data(response)["data"]["requirementId"], 31)
        call = source_request.call_args.kwargs
        self.assertEqual(call["method"], "POST")
        self.assertEqual(call["idempotency_key"], "request-31")
        self.assertNotIn("idempotencyKey", call["payload"])
        for field in ("requirementType", "priority", "devYear", "devMonth", "ownerUserId", "owner"):
            self.assertNotIn(field, call["payload"])

    @patch("maijie_mall_api.views_product_requirements.request_requirement_json")
    def test_form_options_are_forwarded(self, source_request):
        source_request.return_value = {
            "requirementTypes": [{"value": "产品优化", "label": "产品优化"}],
            "priorities": [{"value": "P2", "label": "P2"}],
        }
        response = product_requirement_form_options(self.request(
            "get",
            "/product-requirements/form-options",
        ))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(source_request.call_args.kwargs, {"path": "form-options"})

    @patch("maijie_mall_api.views_product_requirements.request_requirement_json")
    def test_list_and_status_records_are_forwarded(self, source_request):
        source_request.return_value = {"items": []}
        list_response = product_requirements(self.request("get", "/product-requirements", {
            "sourceId": "product-card:commodity:9",
            "scope": "all",
        }))
        self.assertEqual(list_response.status_code, 200)
        self.assertEqual(source_request.call_args.kwargs["query"], {
            "sourceId": "product-card:commodity:9",
            "productArchiveIds": None,
            "scope": "all",
        })

        status_response = product_requirement_status_records(self.request(
            "post",
            "/product-requirements/status-records",
            {"sourceIds": ["product-card:commodity:9"]},
        ))
        self.assertEqual(status_response.status_code, 200)
        self.assertEqual(source_request.call_args.kwargs["path"], "status-records")

    @patch("maijie_mall_api.views_product_requirements.request_requirement_json")
    def test_detail_forwards_product_scope(self, source_request):
        source_request.return_value = {"requirementId": 31}
        response = product_requirement_detail(self.request("get", "/product-requirements/31", {
            "sourceId": "product-card:commodity:9",
            "productArchiveIds": "88,89",
        }), 31)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(source_request.call_args.kwargs["query"], {
            "sourceId": "product-card:commodity:9",
            "productArchiveIds": "88,89",
        })

    @patch("maijie_mall_api.views_product_requirements.request_requirement_image")
    def test_image_proxy_requires_mall_login_and_forwards_scope(self, source_image):
        source_image.return_value = "image response"
        response = product_requirement_attachment_image(self.request(
            "get", "/product-requirements/31/attachments/12/image",
            {"sourceId": "commodity:9", "productArchiveIds": "88"},
        ), 31, 12)
        self.assertEqual(response, "image response")
        self.assertEqual(source_image.call_args.kwargs, {
            "path": "31/attachments/12/image",
            "query": {"sourceId": "commodity:9", "productArchiveIds": "88"},
        })
        source_image.reset_mock()
        request = self.request("get", "/product-requirements/31/attachments/12/image")
        request.auth_user_id = ""
        denied = product_requirement_attachment_image(request, 31, 12)
        self.assertEqual(denied.status_code, 401)
        source_image.assert_not_called()

    @patch("maijie_mall_api.views_product_requirements.request_requirement_json")
    def test_delete_forwards_actor_and_product_scope_to_development_management(self, source_request):
        source_request.return_value = {"requirementId": 31, "deleted": True}
        response = product_requirement_detail(self.request(
            "delete", "/product-requirements/31?sourceId=commodity:9&productArchiveIds=88,89",
        ), 31)

        self.assertEqual(response.status_code, 200, self.data(response))
        self.assertTrue(self.data(response)["data"]["deleted"])
        self.assertEqual(source_request.call_args.kwargs, {
            "path": "31", "method": "DELETE",
            "query": {"sourceId": "commodity:9", "productArchiveIds": "88,89"},
        })

    @patch("maijie_mall_api.views_product_requirements.request_requirement_json")
    def test_resubmit_streams_multipart_and_forwards_scope(self, source_request):
        source_request.return_value = {"requirementId": 31, "stage": "待审核"}
        request = self.factory.post(
            "/product-requirements/31/resubmit?sourceId=commodity:9&productArchiveIds=88",
            data={
                "payload": json.dumps({"description": "new", "expectedOutcome": "", "keepAttachmentIds": []}),
                "file": SimpleUploadedFile("test.txt", b"streamed content"),
            },
        )
        request.auth_user_id = "mall-user"
        response = product_requirement_resubmit(request, 31)
        self.assertEqual(response.status_code, 200, self.data(response))
        kwargs = source_request.call_args.kwargs
        self.assertEqual(kwargs["path"], "31/resubmit")
        self.assertEqual(kwargs["query"], {"sourceId": "commodity:9", "productArchiveIds": "88"})
        self.assertEqual(kwargs["timeout_seconds"], 100)
        self.assertEqual(kwargs["content_length"], int(request.META["CONTENT_LENGTH"]))
        self.assertEqual(sum(map(len, kwargs["raw_body"])), kwargs["content_length"])

    @patch("maijie_mall_api.views_product_requirements.request_requirement_json")
    def test_resubmit_rejects_requests_above_gateway_limit(self, source_request):
        request = self.factory.post("/product-requirements/31/resubmit", data={"payload": "{}"})
        request.META["CONTENT_LENGTH"] = str(200 * 1024 * 1024 + 1)
        response = product_requirement_resubmit(request, 31)
        self.assertEqual(response.status_code, 413, self.data(response))
        source_request.assert_not_called()

    @override_settings(
        DEV_MANAGEMENT_REQUIREMENTS={"BASE_URL": "http://dev-management-backend:8000/internal/dev-management/v1/mall-requirements"},
        SERVICE_NAME="maijie-mall-backend", AUTH_SERVICE_INTROSPECTION_SECRET="test-secret",
    )
    @patch("maijie_mall_api.dev_management_source.urllib.request.urlopen")
    def test_source_client_preserves_stream_length_and_timeout(self, urlopen):
        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self):
                return b'{"ok":true,"data":{"stage":"\u5f85\u5ba1\u6838"}}'

        urlopen.return_value = Response()
        request = self.request("post", "/product-requirements/31", {})
        request.META["HTTP_AUTHORIZATION"] = "Bearer test-token"
        stream = iter([b"one", b"two"])
        result = request_requirement_json(
            request, path="31/resubmit", method="POST", raw_body=stream,
            content_type="multipart/form-data; boundary=test", content_length=6, timeout_seconds=150,
        )
        self.assertEqual(result["stage"], "待审核")
        source_request = urlopen.call_args.args[0]
        self.assertIs(source_request.data, stream)
        self.assertEqual(source_request.get_header("Content-length"), "6")
        self.assertEqual(urlopen.call_args.kwargs["timeout"], 150)

    @override_settings(
        DEV_MANAGEMENT_REQUIREMENTS={"BASE_URL": "http://dev-management-backend:8000/internal/dev-management/v1/mall-requirements"},
        SERVICE_NAME="maijie-mall-backend", AUTH_SERVICE_INTROSPECTION_SECRET="test-secret",
    )
    @patch("maijie_mall_api.dev_management_source.urllib.request.urlopen")
    def test_image_client_streams_binary_and_closes_upstream(self, urlopen):
        class ImageResponse:
            def __init__(self):
                self.body = BytesIO(b"image bytes")
                self.headers = Message()
                self.headers["Content-Type"] = "image/png"
                self.headers["Content-Length"] = "11"
                self.closed = False

            def read(self, size):
                return self.body.read(size)

            def close(self):
                self.closed = True

        source = ImageResponse()
        urlopen.return_value = source
        request = self.request("get", "/image")
        request.META["HTTP_AUTHORIZATION"] = "Bearer test-token"
        response = request_requirement_image(request, path="31/attachments/12/image", query={"sourceId": "commodity:9"})
        self.assertEqual(response["Content-Type"], "image/png")
        self.assertEqual(response["Cache-Control"], "private, no-store")
        self.assertEqual(b"".join(response.streaming_content), b"image bytes")
        self.assertTrue(source.closed)
        upstream = urlopen.call_args.args[0]
        self.assertIn("31/attachments/12/image", upstream.full_url)
        self.assertEqual(upstream.get_header("Authorization"), "Bearer test-token")

        source = ImageResponse()
        source.headers.replace_header("Content-Type", "text/html")
        urlopen.return_value = source
        with self.assertRaises(DevManagementRequirementError):
            request_requirement_image(request, path="31/attachments/12/image", query={})
        self.assertTrue(source.closed)

    @patch("maijie_mall_api.views_feedback.request_requirement_json")
    def test_title_sequence_is_read_from_the_selected_archive_product(self, source_request):
        source_request.return_value = {
            "dateCode": "260917",
            "sequence": 1,
            "sequenceCode": "01",
        }
        response = product_feedback_title_sequence(self.request(
            "post",
            "/product-feedback/title-sequence",
            {"productArchiveId": 47, "titlePrefix": "关于「尊享款讲台-001」的问题"},
        ))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.data(response)["data"]["sequenceCode"], "01")
        self.assertEqual(source_request.call_args.kwargs, {
            "path": "title-sequence",
            "method": "POST",
            "payload": {
                "productArchiveId": 47,
                "titlePrefix": "关于「尊享款讲台-001」的问题",
            },
        })
