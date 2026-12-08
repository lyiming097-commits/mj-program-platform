import json
import tempfile
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from .product_archive_promotion import (
    ProductArchivePromotionError,
    build_product_archive_payload,
    submit_conversion_to_product_archive,
)


class FakeResponse:
    def __init__(self, payload, status=201):
        self.payload = payload
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def read(self):
        return json.dumps(self.payload, ensure_ascii=False).encode("utf-8")


def conversion_request(snapshot):
    return SimpleNamespace(snapshot=snapshot, request_id=uuid.uuid4(), revision=3)


def conversion_snapshot(image_url=""):
    return {
        "schemaVersion": 2,
        "product": {
            "name": "尊享款讲台",
            "fullName": "尊享款智慧讲台",
            "kingdeeCode": "9.1.12.9001",
            "lifecycle": "新产品",
            "packagingMethod": "木架包装",
            "configurationInfo": "标准配置",
            "packageSize": {"length": "120", "width": "70", "height": "90"},
            "grossWeight": "65.5",
            "optionalProductIds": [71, 72],
            "model": "MJ-JT-01",
            "brand": "迈杰",
            "unit": "台",
            "archiveParameters": [{
                "id": "mall-local-row",
                "scheme": "尺寸：1200mm",
                "tender": "尺寸：1200mm",
                "bid": "尺寸：1200mm",
            }],
        },
        "classification": {
            "targetCategory": {"names": ["自制设备", "智能讲台", "讲台系列产品"]},
        },
        "media": [{"index": 0, "sourceUrl": image_url}] if image_url else [],
    }


class ProductArchivePromotionTests(SimpleTestCase):
    def test_payload_maps_frozen_fields_and_omits_mall_parameter_ids(self):
        payload = build_product_archive_payload(conversion_request(conversion_snapshot()))

        self.assertEqual(payload["product"]["name"], "尊享款智慧讲台")
        self.assertEqual(payload["product"]["shortName"], "尊享款讲台")
        self.assertEqual(payload["product"]["optionalProductIds"], [71, 72])
        self.assertEqual(payload["product"]["productDomain"], "自制设备")
        self.assertEqual(payload["parameters"]["unique"], [{
            "bid": "尺寸：1200mm",
            "tender": "尺寸：1200mm",
            "scheme": "尺寸：1200mm",
        }])
        self.assertNotIn("id", payload["parameters"]["unique"][0])

    @override_settings(
        SERVICE_NAME="maijie-mall-backend",
        AUTH_SERVICE_INTROSPECTION_SECRET="mall-secret",
        MEDIA_URL="/maijie-mall-media/",
        PRODUCT_ARCHIVE_CATALOG={
            "BASE_URL": "http://product-archive-backend:8000/api/internal/product-catalog/",
            "PRODUCTS_PATH": "products/",
            "CREATE_TIMEOUT_SECONDS": 120,
        },
    )
    @patch("maijie_mall_api.product_archive_promotion.urllib.request.urlopen")
    def test_submission_streams_local_images_with_stable_idempotency_key(self, urlopen):
        with tempfile.TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            image_path = Path(media_root) / "products" / "temp" / "front.png"
            image_path.parent.mkdir(parents=True)
            image_bytes = b"\x89PNG\r\n\x1a\nmall-image"
            image_path.write_bytes(image_bytes)
            request_record = conversion_request(
                conversion_snapshot("/maijie-mall-media/products/temp/front.png"),
            )
            urlopen.return_value = FakeResponse({
                "ok": True,
                "product": {"id": 91001, "name": "尊享款智慧讲台"},
            })

            result, idempotency_key = submit_conversion_to_product_archive(request_record)
            outgoing = urlopen.call_args.args[0]
            body = b"".join(outgoing.data)

        self.assertEqual(result["product"]["id"], 91001)
        self.assertEqual(
            idempotency_key,
            f"mall-conversion-{request_record.request_id}-r3",
        )
        self.assertEqual(int(outgoing.get_header("Content-length")), len(body))
        self.assertEqual(outgoing.get_header("Idempotency-key"), idempotency_key)
        self.assertIn(image_bytes, body)
        self.assertIn("尊享款智慧讲台".encode("utf-8"), body)
        self.assertIn(b'"optionalProductIds":[71,72]', body)

    def test_incomplete_parameter_is_rejected_before_remote_call(self):
        snapshot = conversion_snapshot()
        snapshot["product"]["archiveParameters"][0]["bid"] = ""

        with self.assertRaises(ProductArchivePromotionError) as raised:
            build_product_archive_payload(conversion_request(snapshot))

        self.assertEqual(raised.exception.code, "CONVERSION_PARAMETERS_INCOMPLETE")
        self.assertEqual(raised.exception.status, 422)
