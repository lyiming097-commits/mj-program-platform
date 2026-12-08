from ._test_response import close_test_response
import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.test import Client, RequestFactory, TestCase, override_settings
from django.utils import timezone

from .conversion_contract import create_conversion_request
from .models import (
    AppUser,
    AuditLog,
    Category,
    Product,
    ProductCatalog,
    Task,
    TempProduct,
    TempProductConversionRequest,
)
from .service_auth import InternalServiceAuthError, validate_internal_service_request
from .product_source import sync_product_catalog
from .views_internal import internal_conversion_requests
from .views_workflow import temp_products


VERIFIED_PRODUCT_ARCHIVE = {
    "ok": True,
    "serviceName": "product-archive-backend",
    "appId": "product-archive",
}


class FakeAuthResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def read(self):
        return json.dumps(self.payload).encode("utf-8")


class InternalConversionServiceAuthTests(TestCase):
    @patch(
        "maijie_mall_api.service_auth._validation_url",
        return_value="http://auth-backend:8000/api/internal/auth/service/validate",
    )
    @patch("maijie_mall_api.service_auth.urllib.request.urlopen")
    def test_service_credentials_and_trace_id_are_forwarded_to_auth(
        self,
        urlopen,
        _validation_url,
    ):
        urlopen.return_value = FakeAuthResponse(VERIFIED_PRODUCT_ARCHIVE)
        request = RequestFactory().get(
            "/api/internal/maijie-mall/v1/product-conversion-requests",
            HTTP_X_INTERNAL_SERVICE="product-archive-backend",
            HTTP_X_INTERNAL_AUTH_SECRET="archive-service-secret",
            HTTP_X_REQUEST_ID="archive-request-123",
        )

        identity = validate_internal_service_request(
            request,
            allowed_services=("product-archive-backend",),
        )

        self.assertEqual(identity["appId"], "product-archive")
        auth_request = urlopen.call_args.args[0]
        self.assertEqual(
            auth_request.get_header("X-internal-service"),
            "product-archive-backend",
        )
        self.assertEqual(
            auth_request.get_header("X-internal-auth-secret"),
            "archive-service-secret",
        )
        self.assertEqual(
            auth_request.get_header("X-request-id"),
            "archive-request-123",
        )

    @patch(
        "maijie_mall_api.service_auth._validation_url",
        return_value="http://auth-backend:8000/api/internal/auth/service/validate",
    )
    @patch("maijie_mall_api.service_auth.urllib.request.urlopen")
    def test_authenticated_non_archive_service_is_not_allowed(
        self,
        urlopen,
        _validation_url,
    ):
        urlopen.return_value = FakeAuthResponse({
            "ok": True,
            "serviceName": "crm-backend",
            "appId": "crm",
        })
        request = RequestFactory().get(
            "/api/internal/maijie-mall/v1/product-conversion-requests",
            HTTP_X_INTERNAL_SERVICE="crm-backend",
            HTTP_X_INTERNAL_AUTH_SECRET="valid-crm-secret",
            HTTP_X_REQUEST_ID="crm-request-123",
        )

        with self.assertRaises(InternalServiceAuthError) as raised:
            validate_internal_service_request(
                request,
                allowed_services=("product-archive-backend",),
            )

        self.assertEqual(raised.exception.status_code, 403)
        self.assertEqual(raised.exception.code, "INTERNAL_SERVICE_FORBIDDEN")


class InternalConversionRequestTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.auth_patch = patch(
            "maijie_mall_api.views_internal.validate_internal_service_request",
            return_value=VERIFIED_PRODUCT_ARCHIVE,
        )
        self.validate_service = self.auth_patch.start()
        self.addCleanup(self.auth_patch.stop)

        self.submitter = AppUser.objects.create(
            auth_user_id="mall-user-1",
            name="商城提交人",
        )
        self.root_category = Category.objects.create(
            name="自制设备",
            source_origin="product_archive",
            status="active",
        )
        self.middle_category = Category.objects.create(
            name="智能讲台系列产品",
            parent=self.root_category,
            source_origin="product_archive",
            status="active",
        )
        self.pending_category = Category.objects.create(
            name="测试待审核分类",
            parent=self.middle_category,
            source_origin="temp_pending",
            status="inactive",
        )
        self.catalog = ProductCatalog.objects.create(
            name="自制设备",
            code="conversion-test-own-device",
        )
        self.temp_product = TempProduct.objects.create(
            name="测试讲台",
            full_name="迈杰测试智能讲台",
            kingdee_code="KD-TEMP-001",
            lifecycle="新产品",
            packaging_method="木箱包装",
            configuration_info="标准配置",
            sku="TEMP-SKU-001",
            model="MJ-TEMP-001",
            brand="迈杰",
            category="旧分类文本",
            target_category=self.pending_category,
            target_mall_catalog=self.catalog,
            unit="台",
            supplier="迈杰",
            purchase_cycle="7 天",
            guide_price="6800.50",
            cost_price="4200.00",
            tags="讲台,教学",
            usage_guide="用于多媒体教学",
            description="临时产品完整说明",
            specs="备用参数文本",
            archive_parameters=[{
                "id": "TEMP-PARAM-1",
                "scheme": "台面长度 1200mm",
                "tender": "台面长度不少于 1200mm",
                "bid": "响应台面长度 1200mm",
            }],
            internal_remark="仅审核人员可见",
            customization_config={"enabled": True, "fields": ["台面颜色"]},
            image_url=json.dumps([
                "/maijie-mall-media/conversion-tests/front.png",
                "/maijie-mall-media/conversion-tests/side.png",
            ]),
            attrs=[{"key": "颜色", "value": "深灰"}],
            conversion_status="pending",
            conversion_note="请录入产品档案",
            conversion_requested_by=self.submitter,
            conversion_requested_at=timezone.now(),
            remark="提交人备注",
            created_by=self.submitter,
        )
        self.conversion = create_conversion_request(
            self.temp_product,
            self.submitter,
            self.temp_product.conversion_note,
        )
        self.task = Task.objects.create(
            title="审核商品：测试讲台",
            content=self.temp_product.conversion_note,
            priority="high",
            status="pending",
            task_type="temp_product_conversion",
            reference_type="temp_product",
            reference_id=self.temp_product.id,
            created_by=self.submitter,
            history=[{"action": "submit", "operator": self.submitter.name}],
        )

    @staticmethod
    def response_json(response):
        return json.loads(response.content.decode("utf-8"))

    def get(self, path, *, query=None, request_id=None, action=None, media_index=None):
        request = self.factory.get(
            path,
            data=query or {},
            HTTP_X_REQUEST_ID="mall-internal-test-request",
        )
        return internal_conversion_requests(
            request,
            request_id=request_id,
            action=action,
            media_index=media_index,
        )

    def decide(self, payload, *, key="decision-key-1", conversion=None):
        conversion = conversion or self.conversion
        request = self.factory.put(
            f"/api/internal/maijie-mall/v1/product-conversion-requests/{conversion.request_id}/decision",
            data=json.dumps(payload),
            content_type="application/json",
            HTTP_X_REQUEST_ID="archive-callback-request",
            HTTP_IDEMPOTENCY_KEY=key,
        )
        return internal_conversion_requests(
            request,
            request_id=conversion.request_id,
            action="decision",
        )

    def approval_payload(self, **overrides):
        payload = {
            "revision": self.conversion.revision,
            "decision": "approved",
            "reviewer": {
                "userId": "archive-reviewer-1",
                "name": "产品档案审核人",
                "actorUserId": "archive-actor-1",
                "actorName": "产品档案操作人",
            },
            "note": "资料无误，同意转正",
            "archiveProduct": {
                "id": 91001,
                "kingdeeCode": "KD-FORMAL-001",
                "name": "迈杰测试智能讲台",
            },
        }
        payload.update(overrides)
        return payload

    def rejection_payload(self, **overrides):
        payload = {
            "revision": self.conversion.revision,
            "decision": "rejected",
            "reviewer": {
                "userId": "archive-reviewer-1",
                "name": "产品档案审核人",
            },
            "note": "产品型号与图片不一致",
        }
        payload.update(overrides)
        return payload

    def test_list_and_detail_return_complete_immutable_snapshot(self):
        list_response = self.get(
            "/api/internal/maijie-mall/v1/product-conversion-requests",
        )
        detail_response = self.get(
            f"/api/internal/maijie-mall/v1/product-conversion-requests/{self.conversion.request_id}",
            request_id=self.conversion.request_id,
        )

        self.assertEqual(list_response.status_code, 200)
        self.assertEqual(detail_response.status_code, 200)
        listed = self.response_json(list_response)["data"]["items"]
        detail = self.response_json(detail_response)["data"]
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0], detail)
        self.assertEqual(detail["requestId"], str(self.conversion.request_id))
        self.assertEqual(detail["tempProductId"], self.temp_product.id)
        self.assertEqual(detail["revision"], 1)
        self.assertEqual(detail["status"], "pending")
        self.assertEqual(detail["submission"]["note"], "请录入产品档案")
        self.assertEqual(detail["submission"]["submitter"], {
            "userId": "mall-user-1",
            "name": "商城提交人",
        })

        snapshot = detail["snapshot"]
        self.assertEqual(snapshot["schemaVersion"], 2)
        self.assertEqual(snapshot["product"], {
            "name": "测试讲台",
            "fullName": "迈杰测试智能讲台",
            "kingdeeCode": "KD-TEMP-001",
            "lifecycle": "新产品",
            "packagingMethod": "木箱包装",
            "configurationInfo": "标准配置",
            "packageSize": {
                "length": "",
                "width": "",
                "height": "",
                "volumeM3": "",
            },
            "grossWeight": "",
            "optionalProductIds": [],
            "sku": "TEMP-SKU-001",
            "model": "MJ-TEMP-001",
            "brand": "迈杰",
            "legacyCategoryText": "旧分类文本",
            "unit": "台",
            "supplier": "迈杰",
            "purchaseCycle": "7 天",
            "guidePrice": "6800.50",
            "costPrice": "4200.00",
            "tags": "讲台,教学",
            "usageGuide": "用于多媒体教学",
            "description": "临时产品完整说明",
            "specs": "备用参数文本",
            "archiveParameters": [{
                "id": "TEMP-PARAM-1",
                "scheme": "台面长度 1200mm",
                "tender": "台面长度不少于 1200mm",
                "bid": "响应台面长度 1200mm",
            }],
            "internalRemark": "仅审核人员可见",
            "customizationConfig": {"enabled": True, "fields": ["台面颜色"]},
            "attrs": [{"key": "颜色", "value": "深灰"}],
            "remark": "提交人备注",
        })
        self.assertEqual(
            snapshot["classification"]["targetCategory"]["names"],
            ["自制设备", "智能讲台系列产品", "测试待审核分类"],
        )
        self.assertEqual(
            snapshot["classification"]["targetCategory"]["mallCategoryId"],
            self.pending_category.id,
        )
        self.assertEqual(
            snapshot["classification"]["targetMallCatalog"]["mallCatalogId"],
            self.catalog.id,
        )
        self.assertEqual(
            [entry["sourceUrl"] for entry in snapshot["media"]],
            [
                "/maijie-mall-media/conversion-tests/front.png",
                "/maijie-mall-media/conversion-tests/side.png",
            ],
        )
        self.assertTrue(snapshot["media"][0]["downloadPath"].endswith("/media/0"))

        frozen_snapshot = self.conversion.snapshot
        self.temp_product.full_name = "提交后被修改的名称"
        self.temp_product.archive_parameters = [{"scheme": "提交后被修改的参数"}]
        self.temp_product.save(update_fields=["full_name", "archive_parameters", "updated_at"])
        refreshed = self.response_json(self.get(
            f"/api/internal/maijie-mall/v1/product-conversion-requests/{self.conversion.request_id}",
            request_id=self.conversion.request_id,
        ))["data"]["snapshot"]
        self.assertEqual(refreshed["product"]["fullName"], "迈杰测试智能讲台")
        self.conversion.refresh_from_db()
        self.assertEqual(self.conversion.snapshot, frozen_snapshot)

    def test_media_endpoint_streams_only_snapshotted_local_media(self):
        with tempfile.TemporaryDirectory() as media_root:
            image_path = Path(media_root) / "conversion-tests" / "front.png"
            image_path.parent.mkdir(parents=True)
            image_path.write_bytes(b"snapshot-image-bytes")
            with override_settings(MEDIA_ROOT=media_root, MEDIA_URL="/maijie-mall-media/"):
                response = self.get(
                    f"/api/internal/maijie-mall/v1/product-conversion-requests/{self.conversion.request_id}/media/0",
                    request_id=self.conversion.request_id,
                    action="media",
                    media_index=0,
                )

                self.assertEqual(response.status_code, 200)
                self.assertEqual(b"".join(response.streaming_content), b"snapshot-image-bytes")
                close_test_response(response)

    def test_approval_requires_archive_product_id(self):
        payload = self.approval_payload()
        payload.pop("archiveProduct")

        response = self.decide(payload)

        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.response_json(response)["code"], "ARCHIVE_PRODUCT_ID_REQUIRED")
        self.conversion.refresh_from_db()
        self.assertEqual(self.conversion.status, "pending")

    def test_rejection_requires_review_note(self):
        response = self.decide(self.rejection_payload(note=""))

        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.response_json(response)["code"], "REVIEW_NOTE_REQUIRED")
        self.conversion.refresh_from_db()
        self.assertEqual(self.conversion.status, "pending")

    def test_decision_requires_idempotency_key(self):
        response = self.decide(self.approval_payload(), key="")

        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.response_json(response)["code"], "IDEMPOTENCY_KEY_REQUIRED")

    def test_approval_does_not_create_mall_product_or_activate_pending_category(self):
        products_before = Product.objects.count()

        response = self.decide(self.approval_payload())

        self.assertEqual(response.status_code, 200)
        self.assertEqual(Product.objects.count(), products_before)
        self.assertFalse(Product.objects.filter(product_archive_id=91001).exists())
        self.pending_category.refresh_from_db()
        self.assertEqual(self.pending_category.source_origin, "temp_pending")
        self.assertEqual(self.pending_category.status, "inactive")

        self.temp_product.refresh_from_db()
        self.assertTrue(self.temp_product.converted)
        self.assertEqual(self.temp_product.conversion_status, "converted")
        self.assertEqual(self.temp_product.converted_product_archive_id, 91001)
        self.assertIsNone(self.temp_product.converted_product_id)

    def test_approval_links_an_already_synced_archive_product(self):
        synced_product = Product.objects.create(
            product_archive_id=91001,
            sku="ARCHIVE-91001",
            name="已同步正式产品",
            category=self.root_category,
            status="active",
        )

        response = self.decide(self.approval_payload())

        self.assertEqual(response.status_code, 200)
        self.temp_product.refresh_from_db()
        self.assertEqual(self.temp_product.converted_product_id, synced_product.id)

    @patch("maijie_mall_api.product_source._request_json")
    def test_later_archive_sync_backfills_the_mall_product_link(self, request_json):
        self.conversion.status = "approved"
        self.conversion.archive_product_id = 91001
        self.conversion.archive_product = {"id": 91001}
        self.conversion.save(update_fields=[
            "status", "archive_product_id", "archive_product", "updated_at",
        ])
        self.temp_product.converted = True
        self.temp_product.conversion_status = "converted"
        self.temp_product.converted_product_archive_id = 91001
        self.temp_product.save(update_fields=[
            "converted", "conversion_status", "converted_product_archive_id", "updated_at",
        ])
        request_json.return_value = {
            "ok": True,
            "items": [{
                "id": 91001,
                "label": "迈杰测试智能讲台",
                "abbr": "测试讲台",
                "product_domain": "自制设备",
                "category_a": "智能讲台系列产品",
                "category_b": "讲台系列产品",
                "is_active": True,
            }],
            "total": 1,
        }

        with patch("maijie_mall_api.product_source._fetch_category_nodes", return_value=[]):
            sync_product_catalog(force=True)

        synced_product = Product.objects.get(product_archive_id=91001)
        self.temp_product.refresh_from_db()
        self.assertEqual(self.temp_product.converted_product_id, synced_product.id)

    def test_rejected_product_resubmission_creates_a_new_frozen_revision(self):
        self.conversion.status = "rejected"
        self.conversion.save(update_fields=["status", "updated_at"])
        self.temp_product.conversion_status = "rejected"
        self.temp_product.conversion_review_note = "请修正资料"
        self.temp_product.save(update_fields=[
            "conversion_status", "conversion_review_note", "updated_at",
        ])
        request = self.factory.post(
            f"/temp-products/{self.temp_product.id}/conversion-request",
            data=json.dumps({"note": "资料已修正，请重新审核"}),
            content_type="application/json",
        )
        request.auth_user_id = self.submitter.auth_user_id
        request.auth_user_name = self.submitter.name
        request.auth_can_use_system_admin = False

        response = temp_products(
            request,
            product_id=self.temp_product.id,
            action="conversion-request",
        )

        self.assertEqual(response.status_code, 200)
        latest = self.temp_product.conversion_requests.order_by("-revision").first()
        self.assertEqual(latest.revision, 2)
        self.assertNotEqual(latest.request_id, self.conversion.request_id)
        self.assertEqual(latest.submission_note, "资料已修正，请重新审核")
        self.assertEqual(latest.snapshot["product"]["fullName"], "迈杰测试智能讲台")
        self.temp_product.refresh_from_db()
        self.assertEqual(self.temp_product.conversion_status, "pending")
        self.assertEqual(self.temp_product.conversion_review_note, "")

    def test_identical_callback_is_idempotent_and_closes_task_once(self):
        payload = self.approval_payload()

        first = self.decide(payload, key="approve-once")
        second = self.decide(payload, key="approve-once")

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertTrue(self.response_json(second)["data"]["idempotent"])
        self.assertEqual(
            AuditLog.objects.filter(
                object_type="temp_product_conversion_request",
                object_id=self.conversion.id,
                action="conversion_approved",
            ).count(),
            1,
        )
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, "done")
        self.assertEqual(self.task.history[-1]["action"], "approve")
        self.assertEqual(self.task.history[-1]["operator"], "产品档案审核人")
        self.assertEqual(
            sum(entry.get("action") == "approve" for entry in self.task.history),
            1,
        )

    def test_reusing_idempotency_key_with_different_payload_conflicts(self):
        self.decide(self.approval_payload(), key="reused-key")

        response = self.decide(
            self.approval_payload(note="另一个审核说明"),
            key="reused-key",
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.response_json(response)["code"], "IDEMPOTENCY_KEY_REUSED")

    def test_same_terminal_decision_with_a_new_key_is_idempotent(self):
        payload = self.approval_payload()
        self.decide(payload, key="first-delivery")

        response = self.decide(payload, key="recovered-delivery")

        self.assertEqual(response.status_code, 200)
        self.assertTrue(self.response_json(response)["data"]["idempotent"])
        self.assertEqual(
            AuditLog.objects.filter(
                object_type="temp_product_conversion_request",
                object_id=self.conversion.id,
            ).count(),
            1,
        )

    def test_opposite_decision_after_terminal_state_conflicts(self):
        self.decide(self.approval_payload(), key="approve-key")

        response = self.decide(self.rejection_payload(), key="reject-key")

        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.response_json(response)["code"], "CONVERSION_ALREADY_DECIDED")
        self.conversion.refresh_from_db()
        self.assertEqual(self.conversion.status, "approved")

    def test_callback_revision_must_match_request(self):
        response = self.decide(
            self.approval_payload(revision=self.conversion.revision + 1),
            key="stale-revision",
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.response_json(response)["code"], "STALE_CONVERSION_REVISION")
        self.conversion.refresh_from_db()
        self.assertEqual(self.conversion.status, "pending")

    def test_older_request_is_stale_when_a_newer_revision_exists(self):
        TempProductConversionRequest.objects.create(
            temp_product=self.temp_product,
            revision=self.conversion.revision + 1,
            status="pending",
            snapshot=self.conversion.snapshot,
            submission_note="重新提交",
            submitted_by=self.submitter,
            submitted_user_id=self.submitter.auth_user_id,
            submitted_user_name=self.submitter.name,
            submitted_at=timezone.now(),
        )

        response = self.decide(self.approval_payload(), key="old-request")

        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.response_json(response)["code"], "STALE_CONVERSION_REVISION")

    def test_internal_endpoint_is_restricted_to_product_archive_service(self):
        response = self.get(
            "/api/internal/maijie-mall/v1/product-conversion-requests",
        )

        self.assertEqual(response.status_code, 200)
        self.validate_service.assert_called_with(
            self.validate_service.call_args.args[0],
            allowed_services=("product-archive-backend",),
        )

    def test_invalid_internal_credentials_are_rejected(self):
        self.validate_service.side_effect = InternalServiceAuthError(
            "Missing internal service credentials",
            403,
            "MISSING_INTERNAL_CREDENTIALS",
            "auth-request-id",
        )

        response = self.get(
            "/api/internal/maijie-mall/v1/product-conversion-requests",
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.response_json(response), {
            "ok": False,
            "code": "MISSING_INTERNAL_CREDENTIALS",
            "error": "Missing internal service credentials",
            "requestId": "auth-request-id",
        })

    def test_real_internal_url_without_service_headers_reaches_endpoint_auth(self):
        self.auth_patch.stop()

        response = Client().get(
            "/api/internal/maijie-mall/v1/product-conversion-requests",
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["code"], "MISSING_INTERNAL_CREDENTIALS")
