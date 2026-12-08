import base64
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.test import RequestFactory
from PIL import Image

from product_identity.service_auth import InternalServiceAuthError, validate_internal_service_request

from . import internal_catalog
from .models import (
    ProductArchiveBaseBomMaterial,
    ProductArchiveCategory,
    ProductArchiveCategoryTree,
    ProductArchiveCertificate,
    ProductArchiveCommodity,
    ProductArchiveCommodityProduct,
    ProductArchiveInternalProductCreateRequest,
    ProductArchiveParameter,
    ProductArchiveProduct,
    ProductArchiveProductOptionalGroup,
    ProductArchiveProductOptionalItem,
    ProductArchiveProductParameter,
    ProductArchiveStandardBom,
    ProductArchiveStandardBomNode,
)


VERIFIED_CABLE_MALL = {"ok": True, "serviceName": "cable-mall-backend", "appId": "cable-mall"}
VERIFIED_MAIJIE_MALL = {"ok": True, "serviceName": "maijie-mall-backend", "appId": "maijie-mall"}


class FakeAuthResponse:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def read(self):
        return b'{"ok":true,"serviceName":"cable-mall-backend","appId":"cable-mall"}'


class ProductArchiveServiceAuthTests(TestCase):
    @patch("product_identity.service_auth._validation_url", return_value="http://auth-backend/validate")
    @patch("product_identity.service_auth.urllib.request.urlopen", return_value=FakeAuthResponse())
    def test_service_credentials_are_forwarded_to_auth(self, urlopen, _validation_url):
        request = RequestFactory().get(
            "/api/internal/product-catalog/cables/",
            HTTP_X_INTERNAL_SERVICE="cable-mall-backend",
            HTTP_X_INTERNAL_AUTH_SECRET="catalog-secret",
            HTTP_X_REQUEST_ID="request-1",
        )

        identity = validate_internal_service_request(
            request,
            allowed_services=("cable-mall-backend",),
        )

        self.assertEqual(identity["appId"], "cable-mall")
        auth_request = urlopen.call_args.args[0]
        self.assertEqual(auth_request.get_header("X-internal-service"), "cable-mall-backend")
        self.assertEqual(auth_request.get_header("X-internal-auth-secret"), "catalog-secret")


class ProductArchiveInternalCatalogTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.access = patch(
            "product_archive.internal_catalog.validate_internal_service_request",
            return_value=VERIFIED_CABLE_MALL,
        )
        self.access_mock = self.access.start()
        self.addCleanup(self.access.stop)

    def _create_product(self, fixture_code="WIRE-1", **overrides):
        values = {
            "kingdee_code": "KD-1",
            "name": "六类网线",
            "short_name": "CAT6",
            "model": "305m",
            "brand": "迈杰",
            "unit": "箱",
            "product_domain": "线材",
            "level_two": "综合布线",
            "category": "网线",
            "status": "在售",
            "lifecycle": "成熟产品",
            "payload": {
                "priceInfo": {
                    "a1Approved": "120.50",
                    "salespersonFactor": "0.8",
                    "dealerFactor": "0.8",
                    "budgetFactor": "0.9",
                    "marketFactor": "0.8",
                },
                "configInfo": "六类非屏蔽标准线缆",
                "packageInfo": "纸箱",
                # Legacy aliases must not be used by the internal catalog.
                "sourceProductId": 7007,
            },
        }
        values.update(overrides)
        if "kingdee_code" not in overrides:
            values["kingdee_code"] = (
                "KD-1"
                if fixture_code == "WIRE-1"
                else f"KD-{fixture_code}"
            )
        return ProductArchiveProduct.objects.create(**values)

    def _create_category_path(self):
        domain = ProductArchiveCategory.objects.create(
            key="domain-device",
            name="自制设备",
            level=1,
            sort_order=0,
        )
        level_two = ProductArchiveCategory.objects.create(
            key="category-console",
            parent=domain,
            name="讲台",
            level=2,
            sort_order=0,
        )
        ProductArchiveCategory.objects.create(
            key="category-smart-console",
            parent=level_two,
            name="智慧讲台",
            level=3,
            sort_order=0,
        )

    def _internal_create_payload(self, kingdee_code="9.1.12.9001"):
        return {
            "schemaVersion": 1,
            "product": {
                "kingdeeCode": kingdee_code,
                "name": "内部接口测试讲台",
                "shortName": "接口讲台",
                "model": "API-01",
                "brand": "迈杰",
                "unit": "台",
                "productDomain": "自制设备",
                "levelTwo": "讲台",
                "category": "智慧讲台",
                "status": "在售",
                "lifecycle": "成熟产品",
                "productAttribute": "普通产品",
            },
            "parameters": {"unique": [], "shared": []},
        }

    def _post_internal_create(self, payload, idempotency_key="create-product-1"):
        return self.client.post(
            "/api/internal/product-catalog/products/",
            data=json.dumps(payload, ensure_ascii=False),
            content_type="application/json",
            HTTP_IDEMPOTENCY_KEY=idempotency_key,
        )

    def _post_internal_create_multipart(
        self,
        payload,
        images,
        idempotency_key="create-product-with-images-1",
    ):
        return self.client.post(
            "/api/internal/product-catalog/products/",
            data={
                "payload": json.dumps(payload, ensure_ascii=False),
                "images": [
                    SimpleUploadedFile(name, content, content_type="image/png")
                    for name, content in images
                ],
            },
            HTTP_IDEMPOTENCY_KEY=idempotency_key,
        )

    def test_catalog_exports_only_wire_products_and_sales_fields(self):
        product = self._create_product()
        commodity = ProductArchiveCommodity.objects.create(
            short_name="性价比商品",
            name="性价比商品",
            commodity_attribute="性价比王",
        )
        ProductArchiveCommodityProduct.objects.create(
            commodity=commodity,
            product=product,
        )
        ProductArchiveProductParameter.objects.create(
            code="WIRE-1-P1",
            product=product,
            scheme="支持千兆网络传输",
            tender="招标要求支持千兆网络传输",
            bid="投标响应支持千兆网络传输",
        )
        retired = self._create_product(
            fixture_code="WIRE-2",
            kingdee_code="KD-2",
            lifecycle="淘汰产品",
            payload={"sourceProductId": 7008},
        )
        self._create_product(
            fixture_code="DEVICE-1",
            kingdee_code="KD-3",
            product_domain="合作设备",
        )

        response = self.client.get("/api/internal/product-catalog/cables/")

        self.assertEqual(response.status_code, 200)
        items = response.json()["items"]
        self.assertEqual(len(items), 2)
        active = next(item for item in items if item["id"] == product.pk)
        inactive = next(item for item in items if item["id"] == retired.pk)
        self.assertEqual(active["unit_price"], "120.50")
        self.assertEqual(active["salesperson_price"], "160.00")
        self.assertEqual(active["distributor_price"], "200.00")
        self.assertEqual(active["budget_price"], "230.00")
        self.assertEqual(active["commodity"]["commodityAttribute"], "性价比王")
        self.assertEqual(active["commodity"]["commodityAttributeColor"], "#15803D")
        self.assertEqual(active["commodity"]["commodityAttributeTextColor"], "#15803D")
        self.assertEqual(active["commodity"]["commodityAttributeBackgroundColor"], "#DCFCE7")
        self.assertEqual(active["market_reference_price"], "290.00")
        self.assertIsNone(inactive["salesperson_price"])
        self.assertEqual(active["kingdeeCode"], "KD-1")
        self.assertEqual(active["category_a"], "综合布线")
        self.assertEqual(active["category_b"], "网线")
        self.assertEqual(active["abbr"], "CAT6")
        self.assertEqual(active["label"], "六类网线")
        self.assertEqual(active["lifecycle"], "成熟产品")
        self.assertEqual(active["package_info"], "纸箱")
        self.assertEqual(active["config_info"], "六类非屏蔽标准线缆")
        self.assertEqual(active["plan_para"], "支持千兆网络传输")
        self.assertEqual(active["parameterPreviewRows"], [{
            "id": "WIRE-1-P1",
            "scheme": "支持千兆网络传输",
            "tender": "招标要求支持千兆网络传输",
            "bid": "投标响应支持千兆网络传输",
        }])
        self.assertTrue(active["is_active"])
        self.assertFalse(inactive["is_active"])

    def test_catalog_preserves_a_derived_zero_salesperson_price(self):
        product = self._create_product(
            fixture_code="WIRE-ZERO-SALESPERSON-PRICE",
            payload={"priceInfo": {"a1Approved": 0, "salespersonFactor": 0.8}},
        )

        response = self.client.get("/api/internal/product-catalog/cables/")

        self.assertEqual(response.status_code, 200)
        item = next(row for row in response.json()["items"] if row["id"] == product.pk)
        self.assertEqual(item["salesperson_price"], "0.00")

    def test_catalog_exports_product_service_fee_fields(self):
        product = self._create_product(
            fixture_code="WIRE-FEE",
            payload={
                "priceInfo": {"a1Approved": "120.50"},
                "hasInstallationFee": True,
                "installationFee": "88.129",
                "hasDebuggingFee": "是",
                "debuggingFee": "12.30",
            },
        )

        response = self.client.get(
            "/api/internal/product-catalog/products/",
            {"productIds": str(product.pk), "pageSize": "20"},
        )

        self.assertEqual(response.status_code, 200)
        item = response.json()["items"][0]
        self.assertTrue(item["hasInstallationFee"])
        self.assertEqual(item["installationFee"], "88.13")
        self.assertTrue(item["hasDebuggingFee"])
        self.assertEqual(item["debuggingFee"], "12.30")

    def test_product_catalog_exports_manuals_only_when_requested(self):
        product = self._create_product(
            fixture_code="DEVICE-MANUALS",
            product_domain="自制设备",
            payload={
                "documentUrls": {
                    "productManual": "https://example.com/product-manual.pdf",
                    "installManual": "https://example.com/install-manual.pdf",
                    "manual": "https://example.com/user-manual.pdf",
                    "brochure": "https://example.com/brochure.pdf",
                },
            },
        )

        response = self.client.get(
            "/api/internal/product-catalog/products/",
            {
                "productIds": str(product.pk),
                "includeManuals": "1",
                "pageSize": "20",
            },
        )
        response_without_manuals = self.client.get(
            "/api/internal/product-catalog/products/",
            {"productIds": str(product.pk), "pageSize": "20"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["items"][0]["manuals"],
            [
                {
                    "key": "productManual",
                    "label": "产品说明书",
                    "url": "https://example.com/product-manual.pdf",
                },
                {
                    "key": "installManual",
                    "label": "安装调试说明书",
                    "url": "https://example.com/install-manual.pdf",
                },
                {
                    "key": "manual",
                    "label": "使用说明书",
                    "url": "https://example.com/user-manual.pdf",
                },
            ],
        )
        self.assertNotIn("manuals", response_without_manuals.json()["items"][0])

    def test_mall_catalog_exports_current_a0_and_bom_without_changing_other_prices(self):
        self.access_mock.return_value = VERIFIED_MAIJIE_MALL
        product = self._create_product(payload={"priceInfo": {
            "bomPrice": "3548.00", "a0Factor": "0.6", "a0Auto": 999999,
            "a1Approved": "8000.00", "salespersonFactor": "0.8",
            "costDescription": "内部说明", "bomLink": "内部链接",
        }})
        original_payload = product.payload

        response = self.client.get("/api/internal/product-catalog/products/")

        self.assertEqual(response.status_code, 200)
        row = response.json()["items"][0]
        self.assertEqual(row["a0_price"], "6000.00")
        self.assertEqual(row["bom_price"], "3548.00")
        self.assertEqual(row["unit_price"], "8000.00")
        self.assertEqual(row["salesperson_price"], "10000.00")
        self.assertNotIn("priceInfo", row)
        self.assertNotIn("costDescription", row)
        product.refresh_from_db()
        self.assertEqual(product.payload, original_payload)

    def test_mall_admin_prices_preserve_zero_and_missing_values(self):
        self.access_mock.return_value = VERIFIED_MAIJIE_MALL
        cases = (
            ({"bomPrice": 0, "a0Factor": "0.6"}, "0.00", "0.00"),
            ({"a1Approved": 500, "a0Auto": 999}, None, None),
            ({"bomPrice": "80.12", "a0Factor": 0}, None, "80.12"),
        )
        for index, (price_info, a0, bom) in enumerate(cases):
            with self.subTest(price_info=price_info):
                product = self._create_product(
                    fixture_code=f"ADMIN-PRICE-{index}", payload={"priceInfo": price_info},
                )
                listing = self.client.get("/api/internal/product-catalog/products/", {
                    "productIds": product.pk,
                })
                row = listing.json()["items"][0]
                self.assertEqual(row["a0_price"], a0)
                self.assertEqual(row["bom_price"], bom)
                detail = self.client.get(
                    f"/api/internal/product-catalog/products/{product.pk}/detail/",
                ).json()["item"]
                self.assertEqual(detail["priceInfo"]["a0Auto"], a0)
                self.assertEqual(detail["priceInfo"]["bomPrice"], bom)

    def test_cooperative_catalog_and_detail_keep_exact_bom_a0_without_legacy_fallback(self):
        self.access_mock.return_value = VERIFIED_MAIJIE_MALL
        for index, (bom, factor, expected) in enumerate((("1234.56", 1, "1234.56"),
                                                       ("18250.00", 1, "18250.00"),
                                                       ("", 0.6, None))):
            with self.subTest(bom=bom, factor=factor):
                product = self._create_product(fixture_code=f"COOPERATIVE-{index}", product_domain="合作设备",
                    payload={"priceInfo": {"bomPrice": bom, "a0Factor": factor, "a0Base": 18250}})
                listing = self.client.get("/api/internal/product-catalog/products/", {"productIds": product.pk})
                self.assertEqual(listing.status_code, 200)
                self.assertEqual(listing.json()["items"][0]["a0_price"], expected)
                detail = self.client.get(f"/api/internal/product-catalog/products/{product.pk}/detail/")
                self.assertEqual(detail.status_code, 200)
                self.assertEqual(detail.json()["item"]["priceInfo"]["a0Auto"], expected)
                self.assertNotIn("a0Base", detail.content.decode())

    def test_mall_detail_exports_only_the_two_additional_private_prices(self):
        self.access_mock.return_value = VERIFIED_MAIJIE_MALL
        product = self._create_product(payload={"priceInfo": {
            "bomPrice": "100.00", "a0Factor": "0.6", "a0Auto": 999999,
            "a1Approved": "300.00", "salespersonFactor": "0.75",
            "costDescription": "成本说明", "bomLink": "成本链接",
        }})

        response = self.client.get(f"/api/internal/product-catalog/products/{product.pk}/detail/")

        self.assertEqual(response.status_code, 200)
        detail = response.json()["item"]
        self.assertEqual(detail["priceInfo"]["a0Auto"], "170.00")
        self.assertEqual(detail["priceInfo"]["bomPrice"], "100.00")
        self.assertEqual(detail["priceInfo"]["a1Approved"], "300.00")
        self.assertEqual(detail["priceInfo"]["salespersonAuto"], 400)
        self.assertNotIn("a0Factor", detail["priceInfo"])
        self.assertNotIn("costDescription", detail["priceInfo"])
        self.assertNotIn("bomLink", detail["priceInfo"])
        self.assertNotIn("bomRows", detail)

    def test_other_verified_services_cannot_request_mall_private_prices(self):
        product = self._create_product(payload={"priceInfo": {
            "bomPrice": 100, "a0Factor": "0.6", "a1Approved": 300,
        }})
        for service in (
            "cable-mall-backend", "crm-backend", "competitive-backend",
            "production-order-new-backend", "after-sales-backend",
        ):
            with self.subTest(service=service):
                self.access_mock.return_value = {"ok": True, "serviceName": service}
                response = self.client.get(
                    "/api/internal/product-catalog/products/",
                    {"includeAdminPrices": "true"},
                    HTTP_X_INTERNAL_SERVICE="maijie-mall-backend",
                )
                self.assertEqual(response.status_code, 200)
                row = response.json()["items"][0]
                self.assertNotIn("a0_price", row)
                self.assertNotIn("bom_price", row)
                self.assertEqual(row["unit_price"], "300.00")

        self.access_mock.return_value = {"ok": True, "serviceName": "competitive-backend"}
        detail = self.client.get(
            f"/api/internal/product-catalog/products/{product.pk}/detail/",
            HTTP_X_INTERNAL_SERVICE="maijie-mall-backend",
        ).json()["item"]
        self.assertNotIn("a0Auto", detail["priceInfo"])
        self.assertNotIn("bomPrice", detail["priceInfo"])

    def test_mall_private_prices_do_not_change_cable_or_competitive_profiles(self):
        self.access_mock.return_value = VERIFIED_MAIJIE_MALL
        self._create_product(payload={"priceInfo": {"bomPrice": 100, "a0Factor": "0.6"}})
        for path, query in (
            ("/api/internal/product-catalog/cables/", {}),
            ("/api/internal/product-catalog/products/", {"profile": "competitive"}),
        ):
            with self.subTest(path=path, query=query):
                response = self.client.get(path, query)
                self.assertEqual(response.status_code, 200)
                row = response.json()["items"][0]
                self.assertNotIn("a0_price", row)
                self.assertNotIn("bom_price", row)

    def test_catalog_product_detail_exports_mall_fields_without_sensitive_price_data(self):
        product = self._create_product(
            fixture_code="DEVICE-DETAIL",
            product_domain="自制设备",
            payload={
                "packageInfo": "纸箱",
                "configInfo": "标准配置",
                "packageSize": {"length": "100", "width": "50", "height": "20"},
                "productSize": {"length": "90", "width": "40", "height": "15"},
                "grossWeight": "18.5",
                "netWeight": "16.2",
                "sizeImage": "/files/product_archive/product_images/size.png",
                "documentUrls": {"brochure": "https://example.com/brochure.pdf"},
                "priceInfo": {
                    "a1Approved": "120.50",
                    "salespersonFactor": "0.8",
                    "dealerFactor": "0.8",
                    "budgetFactor": "0.9",
                    "marketFactor": "0.8",
                    "bomPrice": "80.00",
                    "costDescription": "内部成本",
                },
            },
        )
        ProductArchiveProductParameter.objects.create(
            code="DEVICE-DETAIL-P1",
            product=product,
            scheme="方案参数",
            tender="招标参数",
            bid="投标参数",
        )
        option = self._create_product(
            fixture_code="DEVICE-OPTION",
            product_domain="自制设备",
            name="支架",
            short_name="单屏支架",
            payload={"priceInfo": {"a1Approved": "88.00", "salespersonFactor": 1}},
        )
        group = ProductArchiveProductOptionalGroup.objects.create(
            product=product,
            name="液晶屏支架",
            selection_type=ProductArchiveProductOptionalGroup.SELECTION_SINGLE,
            required=False,
        )
        ProductArchiveProductOptionalItem.objects.create(
            group=group,
            option_product=option,
            quantity="2",
        )
        ProductArchiveCertificate.objects.create(
            code="CERT-DETAIL",
            name="检测报告",
            material_type="检测报告",
            preview_url="https://example.com/certificate.pdf",
            product_ids=[product.pk],
        )

        response = self.client.get(
            f"/api/internal/product-catalog/products/{product.pk}/detail/",
        )

        self.assertEqual(response.status_code, 200)
        detail = response.json()["item"]
        self.assertEqual(detail["packageSize"]["length"], "100")
        self.assertEqual(detail["productSize"]["length"], "90")
        self.assertEqual(detail["netWeight"], "16.2")
        self.assertEqual(
            detail["sizeImageThumb"],
            f"/api/product-archive/products/{product.pk}/image/?slot=size&variant=thumbnail",
        )
        self.assertNotIn("sizeImage", detail)
        self.assertEqual(detail["parameterRows"][0]["scheme"], "方案参数")
        self.assertEqual(detail["documentUrls"]["brochure"], "https://example.com/brochure.pdf")
        self.assertEqual(detail["priceInfo"]["a1Approved"], "120.50")
        self.assertEqual(detail["priceInfo"]["salespersonAuto"], 160)
        self.assertEqual(detail["priceInfo"]["dealerAuto"], 200)
        self.assertEqual(detail["priceInfo"]["budgetAuto"], 230)
        self.assertEqual(detail["priceInfo"]["marketAuto"], 290)
        self.assertNotIn("salespersonApproved", detail["priceInfo"])
        self.assertNotIn("bomPrice", detail["priceInfo"])
        self.assertNotIn("costDescription", detail["priceInfo"])
        self.assertNotIn("bomRows", detail)
        optional_group = detail["optionalGroups"][0]
        self.assertEqual(optional_group["name"], "液晶屏支架")
        self.assertEqual(optional_group["items"][0]["productId"], option.pk)
        self.assertNotIn("priceInfo", optional_group["items"][0])
        self.assertEqual(detail["related"]["certificates"][0]["id"], "CERT-DETAIL")
        self.assertEqual(
            self.access_mock.call_args.kwargs["allowed_services"],
            ("maijie-mall-backend", "competitive-backend"),
        )

    def test_catalog_product_asset_only_serves_file_referenced_by_product_detail(self):
        with TemporaryDirectory() as temporary_directory, override_settings(BASE_DIR=Path(temporary_directory)):
            asset_path = Path(temporary_directory) / "files" / "product_archive" / "product_documents" / "manual.pdf"
            asset_path.parent.mkdir(parents=True)
            asset_path.write_bytes(b"%PDF-1.4\nmall manual")
            product = self._create_product(
                fixture_code="DEVICE-ASSET",
                product_domain="自制设备",
                payload={
                    "documentUrls": {
                        "productManual": "/files/product_archive/product_documents/manual.pdf",
                    },
                },
            )

            response = self.client.get(
                f"/api/internal/product-catalog/products/{product.pk}/asset/",
                {"relativePath": "product_documents/manual.pdf"},
            )
            missing = self.client.get(
                f"/api/internal/product-catalog/products/{product.pk}/asset/",
                {"relativePath": "product_documents/other.pdf"},
            )

            self.assertEqual(response.status_code, 200)
            self.assertEqual(b"".join(response.streaming_content), b"%PDF-1.4\nmall manual")
            self.assertEqual(missing.status_code, 404)

    def test_product_introduction_video_exports_metadata_and_streams_ranges(self):
        with TemporaryDirectory() as temporary_directory, override_settings(BASE_DIR=Path(temporary_directory)):
            video_path = Path(temporary_directory) / "files" / "product_archive" / "product_videos" / "intro.mp4"
            video_path.parent.mkdir(parents=True)
            video_path.write_bytes(b"0123456789")
            product = self._create_product(
                fixture_code="DEVICE-VIDEO",
                product_domain="自制设备",
                payload={"introductionVideo": {
                    "url": "/files/product_archive/product_videos/intro.mp4",
                    "fileName": "产品介绍.mp4",
                }},
            )
            detail_url = f"/api/internal/product-catalog/products/{product.pk}/detail/"
            video_url = f"/api/internal/product-catalog/products/{product.pk}/video/"

            detail = self.client.get(detail_url).json()["item"]
            self.assertEqual(detail["introductionVideo"], {
                "fileName": "产品介绍.mp4", "fileType": "video/mp4", "size": 10,
            })
            self.assertNotIn("url", detail["introductionVideo"])
            partial = self.client.get(video_url, HTTP_RANGE="bytes=3-6")
            self.assertEqual(partial.status_code, 206)
            self.assertEqual(partial["Content-Type"], "video/mp4")
            self.assertEqual(partial["Content-Range"], "bytes 3-6/10")
            self.assertEqual(partial["Cache-Control"], "private, no-store")
            self.assertEqual(b"".join(partial.streaming_content), b"3456")
            unsatisfiable = self.client.get(video_url, HTTP_RANGE="bytes=999-")
            self.assertEqual(unsatisfiable.status_code, 416)
            self.assertEqual(unsatisfiable["Content-Range"], "bytes */10")
            head = self.client.head(video_url)
            self.assertEqual(head.status_code, 200)
            self.assertEqual(head["Accept-Ranges"], "bytes")

            product.payload = {"introductionVideo": {}}
            product.save(update_fields=["payload"])
            self.assertIsNone(self.client.get(detail_url).json()["item"]["introductionVideo"])
            self.assertEqual(self.client.get(video_url).status_code, 404)

    def test_product_video_rejects_unrelated_path_and_unauthorized_service(self):
        with TemporaryDirectory() as temporary_directory, override_settings(BASE_DIR=Path(temporary_directory)):
            product = self._create_product(
                fixture_code="DEVICE-WRONG-VIDEO",
                product_domain="自制设备",
                payload={"introductionVideo": {"url": "/files/product_archive/product_documents/doc.mp4"}},
            )
            url = f"/api/internal/product-catalog/products/{product.pk}/video/"
            self.assertEqual(self.client.get(url).status_code, 404)
            self.assertEqual(
                self.access_mock.call_args.kwargs["allowed_services"], ("maijie-mall-backend",),
            )
            self.access_mock.side_effect = InternalServiceAuthError("Not authorized", 403, "DENIED")
            self.assertEqual(self.client.get(url).status_code, 403)

    def test_catalog_accepts_current_and_legacy_wire_domain_names(self):
        self._create_product(fixture_code="WIRE-ACTIVE", product_domain="教室线材")
        self._create_product(fixture_code="WIRE-CURRENT", product_domain="配套线材")
        self._create_product(fixture_code="WIRE-LEGACY", product_domain="线材")
        self._create_product(fixture_code="DEVICE", product_domain="合作设备")

        response = self.client.get("/api/internal/product-catalog/cables/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            {item["product_domain"] for item in response.json()["items"]},
            {"教室线材", "配套线材", "线材"},
        )

    def test_catalog_exports_category_tree_sort_orders(self):
        ProductArchiveCategoryTree.objects.create(
            key="default",
            items=[
                {"id": "DOMAIN-1", "name": "合作设备", "children": []},
                {
                    "id": "DOMAIN-2",
                    "name": "自制设备",
                    "children": [
                        {"id": "LEVEL-1", "name": "1系列A", "children": []},
                        {
                            "id": "LEVEL-2",
                            "name": "2系列B",
                            "children": [
                                {"id": "CATEGORY-1", "name": "1产品A"},
                                {"id": "CATEGORY-2", "name": "3产品C"},
                            ],
                        },
                    ],
                },
            ],
        )
        sorted_product = self._create_product(
            fixture_code="DEVICE-SORT",
            product_domain="自制设备",
            level_two="2系列B",
            category="3产品C",
            payload={"sourceProductId": 7011},
        )

        response = self.client.get(
            "/api/internal/product-catalog/products/",
            {"productIds": str(sorted_product.pk), "pageSize": "20"},
        )

        self.assertEqual(response.status_code, 200)
        item = response.json()["items"][0]
        self.assertEqual(item["product_domain_sort_order"], 20)
        self.assertEqual(item["category_a_sort_order"], 20)
        self.assertEqual(item["category_b_sort_order"], 20)

    def test_catalog_exports_empty_categories_separately_from_products(self):
        ProductArchiveCategoryTree.objects.create(
            key="default",
            items=[
                {
                    "id": "DOMAIN-EMPTY",
                    "name": "自有软件",
                    "children": [
                        {"id": "SOFTWARE-EMPTY", "name": "软件平台", "children": []},
                    ],
                },
            ],
        )

        response = self.client.get("/api/internal/product-catalog/products/", {"pageSize": "20"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["items"], [])
        self.assertEqual(
            response.json()["categories"],
            [
                {
                    "product_domain": "自有软件",
                    "category_a": "自有软件",
                    "category_b": "自有软件",
                    "category_c": "自有软件",
                    "product_domain_sort_order": 10,
                    "category_a_sort_order": 10,
                    "category_b_sort_order": 10,
                    "category_c_sort_order": 10,
                },
                {
                    "product_domain": "自有软件",
                    "category_a": "自有软件",
                    "category_b": "软件平台",
                    "category_c": "软件平台",
                    "product_domain_sort_order": 10,
                    "category_a_sort_order": 10,
                    "category_b_sort_order": 10,
                    "category_c_sort_order": 10,
                },
            ],
        )

    def test_product_catalog_exports_all_domains_with_filters_and_stable_ids(self):
        self._create_product(product_domain="自制设备")
        self._create_product(
            fixture_code="DEVICE-2",
            name="智慧黑板",
            short_name="黑板",
            model="HB-1",
            kingdee_code="KD-HB-1",
            product_domain="合作设备",
            level_two="显示设备",
            category="智慧黑板",
            payload={},
        )
        self._create_product(
            fixture_code="DEVICE-3",
            name="淘汰显示器",
            product_domain="合作设备",
            lifecycle="淘汰产品",
            payload={"sourceProductId": 7010},
        )

        response = self.client.get(
            "/api/internal/product-catalog/products/",
            {"q": "黑板", "excludeEliminated": "1", "page": "1", "pageSize": "20"},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["total"], 1)
        item = payload["items"][0]
        self.assertGreater(item["id"], 0)
        self.assertEqual(item["product_domain"], "合作设备")
        self.assertEqual(item["category_a"], "显示设备")
        self.assertEqual(item["category_b"], "智慧黑板")
        self.assertEqual(item["kingdeeCode"], "KD-HB-1")
        self.assertIn("合作设备", payload["productDomains"])
        self.assertIn("显示设备", payload["categoriesA"])

    def test_product_catalog_filters_three_level_category_path(self):
        selected = self._create_product(
            fixture_code="CATEGORY-PATH-1",
            product_domain="自制设备",
            level_two="显示设备",
            category="智慧黑板",
        )
        self._create_product(
            fixture_code="CATEGORY-PATH-2",
            product_domain="合作设备",
            level_two="显示设备",
            category="商用显示器",
        )

        response = self.client.get(
            "/api/internal/product-catalog/products/",
            {
                "productDomain": "自制设备",
                "categoryA": "显示设备",
                "categoryB": "智慧黑板",
                "page": "1",
                "pageSize": "20",
            },
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["productDomains"], ["合作设备", "自制设备"])
        self.assertEqual(payload["categoriesA"], ["显示设备"])
        self.assertEqual(payload["categoriesB"], ["智慧黑板"])
        self.assertEqual(payload["total"], 1)
        self.assertEqual([item["id"] for item in payload["items"]], [selected.pk])

    def test_product_catalog_uses_archive_category_order_for_options_and_products(self):
        root = ProductArchiveCategory.objects.create(
            key="root-made",
            name="自制设备",
            level=1,
            sort_order=0,
        )
        later_root = ProductArchiveCategory.objects.create(
            key="root-partner",
            name="合作设备",
            level=1,
            sort_order=1,
        )
        first_second = ProductArchiveCategory.objects.create(
            key="second-platform",
            parent=root,
            name="智能讲台系列产品",
            level=2,
            sort_order=0,
        )
        second_second = ProductArchiveCategory.objects.create(
            key="second-board",
            parent=root,
            name="教室板书系列产品",
            level=2,
            sort_order=1,
        )
        first_third = ProductArchiveCategory.objects.create(
            key="third-platform",
            parent=first_second,
            name="讲台系列产品",
            level=3,
            sort_order=0,
        )
        later_third = ProductArchiveCategory.objects.create(
            key="third-platform-accessory",
            parent=first_second,
            name="讲台附件系列产品",
            level=3,
            sort_order=1,
        )
        second_third = ProductArchiveCategory.objects.create(
            key="third-board",
            parent=second_second,
            name="黑板系列产品",
            level=3,
            sort_order=0,
        )
        first_product = self._create_product(
            fixture_code="ORDER-FIRST",
            name="名称靠后的讲台",
            product_domain=root.name,
            level_two=first_second.name,
            category=first_third.name,
            category_node=first_third,
        )
        later_third_product = self._create_product(
            fixture_code="ORDER-LATER-THIRD",
            name="名称靠前的讲台附件",
            product_domain=root.name,
            level_two=first_second.name,
            category=later_third.name,
            category_node=later_third,
        )
        second_product = self._create_product(
            fixture_code="ORDER-SECOND",
            name="名称靠前的黑板",
            product_domain=root.name,
            level_two=second_second.name,
            category=second_third.name,
            category_node=second_third,
        )
        self._create_product(
            fixture_code="ORDER-LATER-ROOT",
            product_domain=later_root.name,
        )

        response = self.client.get(
            "/api/internal/product-catalog/products/",
            {"productDomain": root.name, "page": "1", "pageSize": "20"},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["productDomains"], [root.name, later_root.name])
        self.assertEqual(payload["categoriesA"], [first_second.name, second_second.name])
        self.assertEqual(
            [item["id"] for item in payload["items"]],
            [first_product.pk, later_third_product.pk, second_product.pk],
        )

        third_response = self.client.get(
            "/api/internal/product-catalog/products/",
            {
                "productDomain": root.name,
                "categoryA": first_second.name,
                "page": "1",
                "pageSize": "20",
            },
        )
        self.assertEqual(third_response.status_code, 200)
        self.assertEqual(
            third_response.json()["categoriesB"],
            [first_third.name, later_third.name],
        )

    def test_product_catalog_can_read_requested_source_ids(self):
        first = self._create_product()
        second = self._create_product(fixture_code="WIRE-2", payload={"sourceProductId": 7008})

        response = self.client.get(
            "/api/internal/product-catalog/products/",
            {"productIds": f"{first.pk},{second.pk}", "pageSize": "200"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            {item["id"] for item in response.json()["items"]},
            {first.pk, second.pk},
        )

    def test_competitive_catalog_profile_only_serializes_requested_page(self):
        first = self._create_product(fixture_code="COMPETITIVE-PAGE-1", name="A 产品")
        second = self._create_product(fixture_code="COMPETITIVE-PAGE-2", name="B 产品")
        self._create_product(fixture_code="COMPETITIVE-PAGE-3", name="C 产品")

        with patch(
            "product_archive.internal_catalog._competitive_catalog_product_payload",
            wraps=internal_catalog._competitive_catalog_product_payload,
        ) as serialize_product:
            response = self.client.get(
                "/api/internal/product-catalog/products/",
                {
                    "page": "2",
                    "pageSize": "1",
                    "profile": "competitive",
                    "includeOptions": "false",
                },
            )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["total"], 3)
        self.assertEqual([item["id"] for item in payload["items"]], [second.pk])
        self.assertEqual(payload["productDomains"], [])
        self.assertEqual(payload["categoriesA"], [])
        self.assertEqual(payload["categoriesB"], [])
        self.assertEqual(payload["categories"], [])
        self.assertNotIn("commodity", payload["items"][0])
        self.assertNotIn("parameterPreviewRows", payload["items"][0])
        self.assertEqual(serialize_product.call_count, 1)
        self.assertNotEqual(first.pk, second.pk)

    def test_product_catalog_boms_exports_full_tree_by_id_and_kingdee_code(self):
        first = ProductArchiveProduct.objects.create(
            kingdee_code="KD-BOM-1",
            name="测试整机一",
            product_domain="自制设备",
        )
        second = ProductArchiveProduct.objects.create(
            kingdee_code="KD-BOM-2",
            name="测试整机二",
            product_domain="自制设备",
        )
        bom = ProductArchiveStandardBom.objects.create(product=first, remark="生产标准BOM")
        parent_material = ProductArchiveBaseBomMaterial.objects.create(
            material_code="MAT-PARENT",
            material_name="主组件",
            material_spec="P-01",
            unit="套",
            supply_type="自制",
            workshop_process=["钣金下料", "装配"],
        )
        child_material = ProductArchiveBaseBomMaterial.objects.create(
            material_code="MAT-CHILD",
            material_name="外购物料",
            material_spec="C-01",
            unit="件",
            supply_type="外购",
        )
        parent = ProductArchiveStandardBomNode.objects.create(
            bom=bom,
            material=parent_material,
            quantity="2",
            sort_order=0,
        )
        ProductArchiveStandardBomNode.objects.create(
            bom=bom,
            parent=parent,
            material=child_material,
            quantity="3",
            sort_order=0,
        )

        response = self.client.get(
            "/api/internal/product-catalog/boms/",
            {"productIds": str(first.pk), "kingdeeCodes": second.kingdee_code},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["total"], 2)
        first_item = next(item for item in payload["items"] if item["product"]["id"] == first.pk)
        second_item = next(item for item in payload["items"] if item["product"]["id"] == second.pk)
        self.assertIsNone(second_item["bom"])
        self.assertFalse(first_item["bom"]["canEdit"])
        self.assertEqual(first_item["bom"]["nodeCount"], 2)
        self.assertEqual(first_item["bom"]["treeRows"][0]["materialCode"], "MAT-PARENT")
        self.assertEqual(first_item["bom"]["treeRows"][0]["workshopProcess"], ["钣金下料", "装配"])
        self.assertEqual(first_item["bom"]["treeRows"][0]["children"][0]["materialCode"], "MAT-CHILD")
        self.assertEqual(first_item["bom"]["treeRows"][0]["children"][0]["extendedQuantity"], "6")

    def test_product_catalog_boms_requires_product_identity(self):
        response = self.client.get("/api/internal/product-catalog/boms/")

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "PRODUCT_IDENTITY_REQUIRED")

    def test_catalog_rejects_unverified_internal_service(self):
        self.access_mock.side_effect = InternalServiceAuthError(
            "rejected",
            403,
            "INTERNAL_SERVICE_FORBIDDEN",
        )

        response = self.client.get("/api/internal/product-catalog/cables/")

        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["code"], "INTERNAL_SERVICE_FORBIDDEN")

    @override_settings(
        PRODUCT_ARCHIVE_PRODUCT_CREATE_ALLOWED_SERVICES=(
            "dev-management-backend",
            "maijie-mall-backend",
        ),
    )
    def test_internal_product_create_uses_write_allowlist_and_requires_auth(self):
        self.access_mock.side_effect = InternalServiceAuthError(
            "rejected",
            403,
            "INTERNAL_SERVICE_FORBIDDEN",
        )

        response = self._post_internal_create({}, idempotency_key="auth-rejected")

        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["code"], "INTERNAL_SERVICE_FORBIDDEN")
        self.assertEqual(
            self.access_mock.call_args.kwargs["allowed_services"],
            ("dev-management-backend", "maijie-mall-backend"),
        )
        self.assertFalse(ProductArchiveProduct.objects.exists())

    def test_internal_product_create_requires_idempotency_key(self):
        self._create_category_path()
        response = self.client.post(
            "/api/internal/product-catalog/products/",
            data=json.dumps(self._internal_create_payload(), ensure_ascii=False),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["code"], "IDEMPOTENCY_KEY_REQUIRED")
        self.assertFalse(ProductArchiveProduct.objects.exists())

    def test_internal_product_create_saves_product_unique_and_shared_parameters(self):
        self._create_category_path()
        self.access_mock.return_value = {
            "ok": True,
            "serviceName": "dev-management-backend",
            "appId": "dev-management",
        }
        ProductArchiveParameter.objects.create(
            code="SHARED-API-1",
            bid="共有投标参数",
            tender="共有招标参数",
            scheme="共有方案参数",
            tag="共有",
            note="来自参数库",
        )
        payload = self._internal_create_payload()
        payload["product"].update({
            "configInfo": "标准配置",
            "packageSize": {"length": "120", "width": "70", "height": "90"},
            "netWeight": "20",
            "hasInstallationFee": True,
            "installationFee": "100.00",
        })
        payload["parameters"] = {
            "unique": [{
                "bid": "独有投标参数",
                "tender": "独有招标参数",
                "scheme": "独有方案参数",
                "tag": "独有",
                "note": "仅当前产品",
            }],
            "shared": [{"sourceParameterId": "SHARED-API-1"}],
        }

        response = self._post_internal_create(payload)

        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertTrue(data["ok"])
        self.assertFalse(data["idempotent"])
        product = ProductArchiveProduct.objects.get(kingdee_code="9.1.12.9001")
        self.assertEqual(data["product"]["id"], product.pk)
        self.assertEqual(data["product"]["packageSize"]["volumeM3"], "0.76")
        self.assertEqual(data["product"]["installationFee"], "100")
        parameters = list(
            ProductArchiveProductParameter.objects.filter(product=product).order_by("id")
        )
        self.assertEqual(len(parameters), 2)
        unique = next(item for item in parameters if item.source_parameter_id is None)
        shared = next(item for item in parameters if item.source_parameter_id is not None)
        self.assertEqual(unique.bid, "独有投标参数")
        self.assertEqual(shared.source_parameter_id, "SHARED-API-1")
        self.assertEqual(shared.bid, "共有投标参数")
        product.refresh_from_db()
        self.assertEqual(product.payload["parameterOrder"], [unique.code, shared.code])
        self.assertEqual(len(data["parameters"]["unique"]), 1)
        self.assertEqual(
            data["parameters"]["shared"][0]["sourceParameterId"],
            "SHARED-API-1",
        )
        create_request = ProductArchiveInternalProductCreateRequest.objects.get()
        self.assertEqual(create_request.source_service, "dev-management-backend")
        self.assertEqual(create_request.product_id, product.pk)

    def test_internal_product_create_is_idempotent_and_rejects_key_reuse(self):
        self._create_category_path()
        payload = self._internal_create_payload()

        first = self._post_internal_create(payload, idempotency_key="same-request")
        replay = self._post_internal_create(payload, idempotency_key="same-request")
        changed_payload = self._internal_create_payload(kingdee_code="9.1.12.9002")
        conflict = self._post_internal_create(
            changed_payload,
            idempotency_key="same-request",
        )

        self.assertEqual(first.status_code, 201)
        self.assertEqual(replay.status_code, 200)
        self.assertTrue(replay.json()["idempotent"])
        self.assertEqual(
            replay.json()["product"]["id"],
            first.json()["product"]["id"],
        )
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(conflict.json()["code"], "IDEMPOTENCY_CONFLICT")
        self.assertEqual(ProductArchiveProduct.objects.count(), 1)
        self.assertEqual(ProductArchiveInternalProductCreateRequest.objects.count(), 1)

    def test_internal_product_create_accepts_images_and_optional_products(self):
        self._create_category_path()
        optional_product = self._create_product(fixture_code="OPTION-1")
        payload = self._internal_create_payload()
        payload["product"]["optionalProductIds"] = [optional_product.pk]
        png_one = b"\x89PNG\r\n\x1a\nfirst-image"
        png_two = b"\x89PNG\r\n\x1a\nsecond-image"

        with TemporaryDirectory() as temporary_directory, override_settings(
            BASE_DIR=Path(temporary_directory),
        ):
            response = self._post_internal_create_multipart(
                payload,
                [("front.png", png_one), ("detail.png", png_two)],
            )

            self.assertEqual(response.status_code, 201)
            product = ProductArchiveProduct.objects.get(kingdee_code="9.1.12.9001")
            cover_url = product.payload["imageData"]
            detail_url = product.payload["detailImages"][0]
            self.assertTrue(cover_url.startswith("/files/product_archive/product_images/"))
            self.assertTrue(detail_url.startswith("/files/product_archive/product_images/"))
            stored_files = sorted(
                (Path(temporary_directory) / "files" / "product_archive" / "product_images").rglob("*")
            )
            stored_files = [path for path in stored_files if path.is_file()]
            self.assertEqual(len(stored_files), 2)
            self.assertEqual({path.read_bytes() for path in stored_files}, {png_one, png_two})
            group = ProductArchiveProductOptionalGroup.objects.get(product=product)
            option = ProductArchiveProductOptionalItem.objects.get(group=group)
            self.assertEqual(group.name, "选配件")
            self.assertEqual(option.option_product_id, optional_product.pk)
            self.assertEqual(response.json()["product"]["optionalProductIds"], [optional_product.pk])

    def test_internal_product_create_multipart_is_idempotent_and_hashes_images(self):
        self._create_category_path()
        payload = self._internal_create_payload()
        first_image = b"\x89PNG\r\n\x1a\nfirst"
        changed_image = b"\x89PNG\r\n\x1a\nchanged"

        with TemporaryDirectory() as temporary_directory, override_settings(
            BASE_DIR=Path(temporary_directory),
        ):
            first = self._post_internal_create_multipart(
                payload,
                [("front.png", first_image)],
                idempotency_key="multipart-replay",
            )
            replay = self._post_internal_create_multipart(
                payload,
                [("front.png", first_image)],
                idempotency_key="multipart-replay",
            )
            conflict = self._post_internal_create_multipart(
                payload,
                [("front.png", changed_image)],
                idempotency_key="multipart-replay",
            )

            self.assertEqual(first.status_code, 201)
            self.assertEqual(replay.status_code, 200)
            self.assertTrue(replay.json()["idempotent"])
            self.assertEqual(conflict.status_code, 409)
            self.assertEqual(conflict.json()["code"], "IDEMPOTENCY_CONFLICT")
            stored_files = [
                path for path in (Path(temporary_directory) / "files").rglob("*")
                if path.is_file()
            ]
            self.assertEqual(len(stored_files), 1)
            self.assertEqual(ProductArchiveProduct.objects.count(), 1)

    def test_internal_product_create_rejects_invalid_image_without_residue(self):
        self._create_category_path()
        with TemporaryDirectory() as temporary_directory, override_settings(
            BASE_DIR=Path(temporary_directory),
        ):
            response = self._post_internal_create_multipart(
                self._internal_create_payload(),
                [("not-image.png", b"not an image")],
                idempotency_key="invalid-image",
            )

            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.json()["code"], "INVALID_IMAGE")
            self.assertFalse(ProductArchiveProduct.objects.exists())
            self.assertFalse(ProductArchiveInternalProductCreateRequest.objects.exists())
            file_root = Path(temporary_directory) / "files"
            self.assertFalse(file_root.exists())

    def test_internal_product_create_rejects_existing_kingdee_code_without_update(self):
        self._create_category_path()
        existing = ProductArchiveProduct.objects.create(
            kingdee_code="9.1.12.9001",
            name="已有产品",
            product_domain="自制设备",
        )

        response = self._post_internal_create(
            self._internal_create_payload(),
            idempotency_key="duplicate-kingdee",
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["code"], "KINGDEE_CODE_CONFLICT")
        existing.refresh_from_db()
        self.assertEqual(existing.name, "已有产品")
        self.assertEqual(ProductArchiveProduct.objects.count(), 1)
        self.assertFalse(ProductArchiveInternalProductCreateRequest.objects.exists())

    def test_internal_product_create_rolls_back_when_shared_parameter_is_missing(self):
        self._create_category_path()
        payload = self._internal_create_payload()
        payload["parameters"]["shared"] = [
            {"sourceParameterId": "SHARED-NOT-FOUND"},
        ]

        response = self._post_internal_create(
            payload,
            idempotency_key="missing-shared-parameter",
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["code"], "SHARED_PARAMETER_NOT_FOUND")
        self.assertFalse(ProductArchiveProduct.objects.exists())
        self.assertFalse(ProductArchiveProductParameter.objects.exists())
        self.assertFalse(ProductArchiveInternalProductCreateRequest.objects.exists())

    def test_internal_product_create_rejects_invalid_category_without_residue(self):
        self._create_category_path()
        payload = self._internal_create_payload()
        payload["product"]["category"] = "不存在的三级分类"

        response = self._post_internal_create(
            payload,
            idempotency_key="invalid-category",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "INVALID_REQUEST")
        self.assertFalse(ProductArchiveProduct.objects.exists())
        self.assertFalse(ProductArchiveInternalProductCreateRequest.objects.exists())

    def test_internal_product_create_explicitly_rejects_certificates(self):
        self._create_category_path()
        payload = self._internal_create_payload()
        payload["certificates"] = []

        response = self._post_internal_create(
            payload,
            idempotency_key="certificates-not-supported",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "CERTIFICATES_NOT_SUPPORTED")
        self.assertFalse(ProductArchiveProduct.objects.exists())

    def test_internal_product_create_rejects_legacy_product_identity_fields(self):
        self._create_category_path()
        for field in ("id", "code", "sourceProductId", "sourceKingdee"):
            with self.subTest(field=field):
                payload = self._internal_create_payload()
                payload["product"][field] = "SRC-4"
                response = self._post_internal_create(
                    payload,
                    idempotency_key=f"legacy-{field}",
                )
                self.assertEqual(response.status_code, 400)
                self.assertEqual(
                    response.json()["code"],
                    "UNSUPPORTED_PRODUCT_IDENTITY_FIELD",
                )
        self.assertFalse(ProductArchiveProduct.objects.exists())

    def test_catalog_identity_projection_ignores_legacy_payload_ids(self):
        product = self._create_product(
            fixture_code="LEGACY-CATALOG-ROW",
            kingdee_code=None,
            payload={
                "sourceProductId": 7007,
                "sourceKingdee": "KD-OLD-SOURCE",
                "kingdeeCode": "KD-OLD-PAYLOAD",
            },
        )

        response = self.client.get("/api/internal/product-catalog/products/")

        self.assertEqual(response.status_code, 200)
        item = next(row for row in response.json()["items"] if row["id"] == product.pk)
        self.assertEqual(item["kingdeeCode"], "")

    def test_catalog_image_reads_only_product_archive_managed_image(self):
        png_bytes = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
        )
        with TemporaryDirectory() as temporary_directory, override_settings(BASE_DIR=Path(temporary_directory)):
            image_path = Path(temporary_directory) / "files" / "product_archive" / "product_images" / "wire.png"
            image_path.parent.mkdir(parents=True)
            image_path.write_bytes(png_bytes)
            product = self._create_product(
                payload={"imageData": "/files/product_archive/product_images/wire.png"},
            )

            response = self.client.get(f"/api/internal/product-catalog/products/{product.pk}/image/")
            preview = self.client.get(
                f"/api/internal/product-catalog/products/{product.pk}/image/?variant=preview"
            )

            self.assertEqual(response.status_code, 200)
            self.assertEqual(response["Content-Type"], "image/jpeg")
            self.assertLessEqual(len(response.content), 500 * 1024)
            with Image.open(io.BytesIO(response.content)) as rendered:
                self.assertEqual(rendered.format, "JPEG")

            self.assertEqual(preview.status_code, 200)
            self.assertLessEqual(len(preview.content), 1024 * 1024)

    def test_catalog_image_can_be_read_by_product_id(self):
        png_bytes = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
        )
        with TemporaryDirectory() as temporary_directory, override_settings(BASE_DIR=Path(temporary_directory)):
            image_path = Path(temporary_directory) / "files" / "product_archive" / "product_images" / "device.png"
            image_path.parent.mkdir(parents=True)
            image_path.write_bytes(png_bytes)
            product = self._create_product(
                product_domain="合作设备",
                payload={"imageData": "/files/product_archive/product_images/device.png"},
            )

            response = self.client.get(
                f"/api/internal/product-catalog/products/{product.pk}/image/"
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/jpeg")
        self.assertLessEqual(len(response.content), 500 * 1024)
        with Image.open(io.BytesIO(response.content)) as rendered:
            self.assertEqual(rendered.format, "JPEG")
