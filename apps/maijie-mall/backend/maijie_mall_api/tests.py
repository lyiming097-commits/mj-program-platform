from ._test_draft_client import with_current_draft_revision
import io
import json
import re
import tempfile
from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.contrib.auth.hashers import check_password, make_password
from django.http import JsonResponse
from django.test import RequestFactory, TestCase, override_settings
from django.utils import timezone
from PIL import Image

from .api_utils import current_user
from .solution_admin_prices import without_admin_prices
from .conversion_contract import create_conversion_request
from .crm_source import CrmSourceError
from .models import (
    AppUser, AuditLog, CartItem, Category, MallPriceAccessSetting, MallPricePreference, Opportunity, Permission, PresalesRecord, Product, Role,
    ProductCatalog, ProductMedia, RoleAssignmentConfig, RoleAssignmentRule, Solution, SolutionItem,
    SolutionWorkingDraft, Task, TempProduct,
)
from .platform import AuthTokenMiddleware, SameOriginWriteMiddleware
from .product_archive_promotion import ProductArchivePromotionError
from .role_assignments import effective_role_codes
from .search_utils import matches_search
from .serializers import cart_item_out, commodity_card_out, product_out, solution_item_out, solution_out, temp_product_out
from .pricing import default_price_preference
from .views_admin import audit_logs, role_assignments, roles
from .views_catalog import (
    cart_items, catalogs, categories, custom_products, discount_products, mall_price_access, mall_price_password_setting, mall_price_preference, product_archive_asset,
    product_archive_detail, product_archive_image, product_archive_video, products, upload,
)
from .views_feedback import product_feedback_title_sequence
from .views_sales import _recalculate, crm_solution_products, customers, export_solution, opportunities, solution_items, solution_working_draft, solutions
from .views_workflow import tasks, temp_products


class AppPlatformTests(TestCase):
    def test_commodity_card_ignores_zero_prices_when_aggregating(self):
        category = Category.objects.create(name="价格回归分类", status="active")
        commodity = {"id": 9901, "name": "零价混合商品", "shortName": "零价混合商品"}
        Product.objects.create(
            name="零价成员", full_name="零价成员", category=category,
            guide_price=0, market_reference_price=0,
            commodity_info={**commodity, "isRepresentative": True}, status="active",
        )
        Product.objects.create(
            name="有效价成员", full_name="有效价成员", category=category,
            guide_price=100, market_reference_price=80,
            commodity_info={**commodity, "isRepresentative": False}, status="active",
        )
        rows = list(Product.objects.filter(commodity_info__id=commodity["id"]).select_related("category", "mall_catalog").prefetch_related("media"))
        card = commodity_card_out(rows, default_price_preference())
        self.assertEqual(card["guide_price"], 100.0)
        self.assertEqual(card["display_price"], 80.0)

        empty_commodity = {"id": 9902, "name": "全零商品", "shortName": "全零商品"}
        Product.objects.create(
            name="全零成员", full_name="全零成员", category=category,
            guide_price=0, market_reference_price=0,
            commodity_info={**empty_commodity, "isRepresentative": True}, status="active",
        )
        empty_rows = list(Product.objects.filter(commodity_info__id=empty_commodity["id"]).select_related("category", "mall_catalog").prefetch_related("media"))
        empty_card = commodity_card_out(empty_rows, default_price_preference())
        self.assertIsNone(empty_card["guide_price"])
        self.assertIsNone(empty_card["display_price"])

    def test_health_endpoints_are_public(self):
        for path in (
            "/api/health/",
            "/api/health/live",
            "/api/health/ready",
            "/api/maijie-mall/health/",
            "/api/maijie-mall/health/live",
            "/api/maijie-mall/health/ready",
        ):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.json()["ok"])

    def test_readiness_reports_database_failure(self):
        for path in ("/api/health/ready", "/api/maijie-mall/health/ready"):
            with self.subTest(path=path):
                with patch(
                    "maijie_mall_api.views.connection.cursor",
                    side_effect=RuntimeError("database unavailable"),
                ):
                    response = self.client.get(path)
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.json()["code"], "DATABASE_UNAVAILABLE")

    def test_app_health_public_paths_are_exact(self):
        response = self.client.get("/api/maijie-mall/health/ready/extra")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["code"], "MISSING_AUTH_TOKEN")

    def test_app_media_requires_platform_authentication(self):
        middleware = AuthTokenMiddleware(lambda _request: JsonResponse({"ok": True}))
        self.assertTrue(middleware._is_protected("/maijie-mall-media/products/example.webp"))

    def test_cross_origin_write_is_blocked(self):
        middleware = SameOriginWriteMiddleware(lambda _request: JsonResponse({"ok": True}))
        request = RequestFactory().post(
            "/api/maijie-mall/session/",
            HTTP_HOST="platform.example.test",
            HTTP_ORIGIN="https://other.example.test",
            HTTP_SEC_FETCH_SITE="cross-site",
        )
        response = middleware(request)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(json.loads(response.content)["code"], "CROSS_ORIGIN_WRITE_BLOCKED")

    @override_settings(
        ALLOWED_HOSTS=["oa.hzmaijie.com"],
        CSRF_TRUSTED_ORIGINS=["https://oa.hzmaijie.com", "https://oa.hzmaijie.com:4433"],
    )
    def test_trusted_public_origin_is_allowed_behind_http_gateway(self):
        middleware = SameOriginWriteMiddleware(lambda _request: JsonResponse({"ok": True}))
        request = RequestFactory().put(
            "/api/maijie-mall/roles/assignments",
            HTTP_HOST="oa.hzmaijie.com:4433",
            HTTP_ORIGIN="https://oa.hzmaijie.com:4433",
        )
        response = middleware(request)
        self.assertEqual(response.status_code, 200)


class SearchUtilsTests(TestCase):
    def test_common_chinese_noun_suffix_is_fuzzy_matched(self):
        self.assertTrue(matches_search("桌子", "固定排桌"))
        self.assertTrue(matches_search("椅子", "学生椅"))

    def test_noun_suffix_fuzzy_match_does_not_drop_arbitrary_zi(self):
        self.assertTrue(matches_search("电子", "电子讲台"))
        self.assertFalse(matches_search("电子", "电源插座"))

    def test_meaningful_queries_tolerate_one_extra_or_mistyped_character(self):
        self.assertTrue(matches_search("钢制10U机柜2", "钢制10U机柜"))
        self.assertTrue(matches_search("钢制10U机桓", "钢制10U机柜"))
        self.assertTrue(matches_search("gz10ujg2", "钢制10U机柜"))
        self.assertFalse(matches_search("钢制10U机柜2", "钢制20U机柜"))
        self.assertFalse(matches_search("桌2", "桌"))


class MallWorkflowTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.category = Category.objects.create(name="多媒体")
        self.product_archive_promotion = patch(
            "maijie_mall_api.views_workflow.submit_conversion_to_product_archive",
            return_value=(
                {
                    "ok": True,
                    "source": "product-archive",
                    "product": {"id": 91001, "name": "已转正产品档案"},
                },
                "mall-conversion-test-r1",
            ),
        )
        self.product_archive_promotion_mock = self.product_archive_promotion.start()
        self.addCleanup(self.product_archive_promotion.stop)

    def request(self, method, path, payload=None, *, user_id="u-001", admin=True):
        payload = with_current_draft_revision(payload, path, user_id)
        request_method = getattr(self.factory, method.lower())
        if method.lower() == "get":
            request = request_method(path, data=payload or {})
        else:
            request = request_method(path, data=json.dumps(payload or {}), content_type="application/json")
        request.auth_user_id = user_id
        request.auth_user_name = f"用户{user_id}"
        request.auth_actor_user_id = ""
        request.auth_actor_name = ""
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = admin
        return request

    def response_json(self, response):
        return json.loads(response.content.decode("utf-8"))

    def unlock_price_settings(self, user_id="u-001", password="price-secret"):
        setting, _ = MallPriceAccessSetting.objects.get_or_create(key="default")
        if not setting.password_hash:
            setting.password_hash = make_password(password)
            setting.save(update_fields=["password_hash", "updated_at"])
        response = mall_price_access(self.request(
            "post", "/mall-price-access", {"password": password}, user_id=user_id, admin=False,
        ))
        self.assertEqual(response.status_code, 200, self.response_json(response))
        return password

    @patch("maijie_mall_api.views_feedback.request_requirement_json")
    def test_product_feedback_title_sequence_uses_the_selected_archive_product(self, source_request):
        source_request.return_value = {
            "dateCode": "260915",
            "sequence": 1,
            "sequenceCode": "01",
        }
        first = product_feedback_title_sequence(self.request(
            "post",
            "/product-feedback/title-sequence",
            {"productArchiveId": 47, "titlePrefix": "关于「尊享款讲台-001」的问题"},
        ))

        self.assertEqual(first.status_code, 200)
        self.assertEqual(first["Cache-Control"], "private, no-store")
        self.assertEqual(self.response_json(first)["data"], {
            "dateCode": "260915",
            "sequence": 1,
            "sequenceCode": "01",
        })
        self.assertEqual(source_request.call_args.kwargs, {
            "path": "title-sequence",
            "method": "POST",
            "payload": {
                "productArchiveId": 47,
                "titlePrefix": "关于「尊享款讲台-001」的问题",
            },
        })

    def test_product_feedback_title_sequence_requires_a_product(self):
        response = product_feedback_title_sequence(self.request(
            "post",
            "/product-feedback/title-sequence",
            {"productArchiveId": ""},
        ))

        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.response_json(response)["code"], "INVALID_PRODUCT_ARCHIVE_ID")

    def test_solution_output_includes_opportunity_order_type(self):
        owner = AppUser.objects.create(auth_user_id="product-business-owner", name="产品业务负责人")
        opportunity = Opportunity.objects.create(
            name="产品业务项目",
            customer_name="客户",
            owner=owner,
            order_type="产品业务",
        )
        solution = Solution.objects.create(opportunity=opportunity, name="产品业务方案")

        output = solution_out(solution)

        self.assertEqual(output["opportunity_order_type"], "产品业务")

    @patch("maijie_mall_api.views_catalog.request_product_detail")
    def test_product_archive_detail_is_read_through_mall_backend(self, request_product_detail):
        product = Product.objects.create(
            name="内部详情商品",
            category=self.category,
            product_archive_id=8801,
            archive_updated_at=timezone.now(),
        )
        request_product_detail.return_value = {"id": 8801, "name": "产品档案详情"}

        response = product_archive_detail(
            self.request(
                "get",
                f"/product-archive-products/{product.product_archive_id}/detail",
                {"refresh": "1"},
            ),
            product_archive_id=product.product_archive_id,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.response_json(response)["data"]["name"], "产品档案详情")
        self.assertEqual(response["Cache-Control"], "private, no-store")
        request_product_detail.assert_called_once_with(
            product.product_archive_id,
            cache_version=product.archive_updated_at.isoformat(),
            force_refresh=True,
        )

    @patch("maijie_mall_api.views_catalog.request_product_asset")
    def test_product_archive_asset_is_read_through_mall_backend(self, request_product_asset):
        product = Product.objects.create(
            name="内部资料商品",
            category=self.category,
            product_archive_id=8802,
        )
        request_product_asset.return_value = {
            "response": io.BytesIO(b"%PDF-1.4\nmall"),
            "content_type": "application/pdf",
            "content_length": "13",
            "content_disposition": 'inline; filename="manual.pdf"',
            "cache_control": "private, max-age=300",
        }

        response = product_archive_asset(
            self.request(
                "get",
                f"/product-archive-products/{product.product_archive_id}/asset",
                {"path": "product_documents/manual.pdf"},
            ),
            product_archive_id=product.product_archive_id,
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.streaming)
        self.assertEqual(b"".join(response.streaming_content), b"%PDF-1.4\nmall")
        self.assertEqual(response["Content-Type"], "application/pdf")
        request_product_asset.assert_called_once_with(
            product.product_archive_id,
            "product_documents/manual.pdf",
            method="GET",
        )

    @patch("maijie_mall_api.views_catalog.request_product_video")
    def test_product_archive_video_streams_range_and_checks_mall_product(self, request_product_video):
        product = Product.objects.create(
            name="介绍视频商品", category=self.category, product_archive_id=8803,
        )
        source = io.BytesIO(b"3456")
        request_product_video.return_value = {
            "response": source, "status": 206, "content_type": "video/mp4",
            "content_length": "4", "content_range": "bytes 3-6/10",
        }
        request = self.request("get", "/product-archive-products/8803/video")
        request.META["HTTP_RANGE"] = "bytes=3-6"
        response = product_archive_video(request, product_archive_id=8803)
        self.assertEqual(response.status_code, 206)
        self.assertEqual(response["Content-Range"], "bytes 3-6/10")
        self.assertEqual(response["Cache-Control"], "private, no-store")
        self.assertEqual(b"".join(response.streaming_content), b"3456")
        self.assertTrue(source.closed)
        request_product_video.assert_called_once_with(8803, method="GET", range_header="bytes=3-6")

        product.is_deleted = True
        product.save(update_fields=["is_deleted"])
        response = product_archive_video(self.request("get", "/product-archive-products/8803/video"), 8803)
        self.assertEqual(response.status_code, 404)
        request_product_video.assert_called_once()

    @patch("maijie_mall_api.views_catalog.request_product_video")
    def test_product_archive_video_head_and_missing_or_unavailable_range(self, request_product_video):
        Product.objects.create(name="视频商品", category=self.category, product_archive_id=8804)
        for status in (200, 416, 404):
            with self.subTest(status=status):
                upstream = io.BytesIO(b"")
                request_product_video.return_value = {
                    "response": upstream, "status": status, "content_type": "video/webm",
                    "content_length": "10" if status == 200 else None,
                    "content_range": "bytes */10" if status == 416 else None,
                }
                request = self.request("get", "/product-archive-products/8804/video")
                if status == 200:
                    request.method = "HEAD"
                response = product_archive_video(request, 8804)
                self.assertEqual(response.status_code, status)
                self.assertTrue(upstream.closed)
                if status == 416:
                    self.assertEqual(response["Content-Range"], "bytes */10")

    def test_solution_item_output_backfills_archive_parameters_for_old_snapshot(self):
        owner = AppUser.objects.create(auth_user_id="solution-owner", name="方案负责人")
        opportunity = Opportunity.objects.create(name="参数项目", customer_name="客户", owner=owner)
        solution = Solution.objects.create(opportunity=opportunity, name="参数方案")
        parameters = [{"id": "1", "scheme": "尺寸规格：L500", "tender": "", "bid": ""}]
        product = Product.objects.create(
            name="讲台",
            sku="PARAM-001",
            category=self.category,
            archive_parameters=parameters,
            usage_guide="尺寸规格：L500/桌面：刨花板",
        )
        item = SolutionItem.objects.create(
            solution=solution,
            product=product,
            snapshot_json={"name": "讲台", "specs": "旧规格"},
        )

        output = solution_item_out(item)

        self.assertEqual(output["snapshot_json"]["archive_parameters"], parameters)
        self.assertEqual(output["snapshot_json"]["usage_guide"], "尺寸规格：L500/桌面：刨花板")
        item.refresh_from_db()
        self.assertNotIn("archive_parameters", item.snapshot_json)

    def test_custom_option_snapshot_is_not_overwritten_by_source_product(self):
        owner = AppUser.objects.create(auth_user_id="custom-option-owner", name="方案负责人")
        opportunity = Opportunity.objects.create(name="定制参数项目", customer_name="客户", owner=owner)
        solution = Solution.objects.create(opportunity=opportunity, name="定制参数方案")
        product = Product.objects.create(
            name="档案标准白板",
            full_name="档案标准白板全称",
            model="ARCHIVE-86",
            brand="档案品牌",
            unit="台",
            sku="CUSTOM-OPTION-SOURCE",
            category=self.category,
            guide_price=1000,
            archive_parameters=[{"scheme": "档案参数", "tender": "", "bid": ""}],
        )
        custom_snapshot = {
            "custom_option_product": True,
            "custom_option_source_product_id": product.id,
            "name": "11111互联书写白板（定制）",
            "short_name": "11111互联书写白板（定制）",
            "full_name": "11111互联书写白板（定制）",
            "model": "定制",
            "brand": "迈杰",
            "unit": "台",
            "image_url": "",
            "category_name": "互联书写白板",
            "category_path": ["自制设备", "智慧教学", "互联书写白板"],
            "primary_category_name": "自制设备",
            "manual_product_ownership": "自有",
            "archive_parameters": [
                {"scheme": "尺寸：1200x900mm", "tender": "尺寸：1200x900mm", "bid": "尺寸：1200x900mm"},
                {"scheme": "类型：单板", "tender": "类型：单板", "bid": "类型：单板"},
            ],
        }
        item = SolutionItem.objects.create(
            solution=solution,
            product=product,
            snapshot_json=custom_snapshot,
        )
        cart_item = CartItem.objects.create(
            user=owner,
            product=product,
            quantity=1,
            unit_price=product.guide_price,
            snapshot_json=custom_snapshot,
        )

        solution_snapshot = solution_item_out(item)["snapshot_json"]
        cart_output = cart_item_out(cart_item)

        self.assertEqual(solution_snapshot["name"], "11111互联书写白板（定制）")
        self.assertEqual(solution_snapshot["model"], "定制")
        self.assertEqual(solution_snapshot["brand"], "迈杰")
        self.assertEqual(solution_snapshot["archive_parameters"], custom_snapshot["archive_parameters"])
        self.assertEqual(solution_snapshot["category_path"], custom_snapshot["category_path"])
        self.assertEqual(cart_output["product_name"], "11111互联书写白板（定制）")
        self.assertEqual(cart_output["product_model"], "定制")
        self.assertEqual(cart_output["product_brand"], "迈杰")
        self.assertIsNone(cart_output["image_url"])

    def test_solution_item_output_preserves_excel_fields_selected_during_manual_match(self):
        owner = AppUser.objects.create(auth_user_id="manual-match-owner", name="方案负责人")
        opportunity = Opportunity.objects.create(name="手动匹配项目", customer_name="客户", owner=owner)
        solution = Solution.objects.create(opportunity=opportunity, name="手动匹配方案")
        product = Product.objects.create(
            name="档案产品名称",
            full_name="档案产品全称",
            model="ARCHIVE-MODEL",
            brand="档案品牌",
            unit="台",
            sku="MANUAL-MATCH-001",
            category=self.category,
            archive_parameters=[{"scheme": "档案参数", "tender": "", "bid": ""}],
            usage_guide="档案使用说明",
        )
        item = SolutionItem.objects.create(
            solution=solution,
            product=product,
            snapshot_json={
                "name": "Excel 产品名称",
                "full_name": "Excel 产品名称",
                "model": "EXCEL-MODEL",
                "brand": "Excel 品牌",
                "unit": "套",
                "archive_parameters": [],
                "manual_match_resolution": {
                    "version": 1,
                    "product_id": product.id,
                    "retained_fields": ["name", "model", "brand", "unit", "parameter"],
                },
            },
        )

        output = solution_item_out(item)["snapshot_json"]

        self.assertEqual(output["name"], "Excel 产品名称")
        self.assertEqual(output["full_name"], "Excel 产品名称")
        self.assertEqual(output["model"], "EXCEL-MODEL")
        self.assertEqual(output["brand"], "Excel 品牌")
        self.assertEqual(output["unit"], "套")
        self.assertEqual(output["archive_parameters"], [])
        self.assertNotIn("usage_guide", output)
        self.assertEqual(
            output["manual_match_resolution"]["retained_fields"],
            ["name", "model", "brand", "unit", "parameter"],
        )

    def test_solution_item_output_backfills_primary_product_category(self):
        root = Category.objects.create(name="合作家具")
        leaf = Category.objects.create(name="课桌椅", parent=root)
        product = Product.objects.create(name="课桌", sku="DESK-001", category=leaf)
        owner = AppUser.objects.create(auth_user_id="category-owner", name="方案负责人")
        opportunity = Opportunity.objects.create(name="分类项目", customer_name="客户", owner=owner)
        solution = Solution.objects.create(opportunity=opportunity, name="分类方案")
        item = SolutionItem.objects.create(
            solution=solution,
            product=product,
            snapshot_json={
                "name": "课桌",
                "category_path": ["自制家具", "课桌椅"],
                "primary_category_name": "自制家具",
            },
        )

        snapshot = solution_item_out(item)["snapshot_json"]

        self.assertEqual(snapshot["category_path"], ["合作家具", "课桌椅"])
        self.assertEqual(snapshot["primary_category_name"], "合作家具")

    def test_solution_item_output_preserves_archive_category_numbering(self):
        root = Category.objects.create(name="1合作设备")
        leaf = Category.objects.create(name="2显示设备", parent=root)
        product = Product.objects.create(name="编号分类商品", category=leaf)
        owner = AppUser.objects.create(auth_user_id="numbered-category-owner", name="方案负责人")
        opportunity = Opportunity.objects.create(name="编号分类项目", customer_name="客户", owner=owner)
        solution = Solution.objects.create(opportunity=opportunity, name="编号分类方案")
        item = SolutionItem.objects.create(solution=solution, product=product, snapshot_json={})

        snapshot = solution_item_out(item)["snapshot_json"]

        self.assertEqual(snapshot["category_path"], ["1合作设备", "2显示设备"])
        self.assertEqual(snapshot["primary_category_name"], "1合作设备")

    def test_temp_product_output_includes_primary_target_category(self):
        root = Category.objects.create(name="合作设备")
        middle = Category.objects.create(name="显示设备", parent=root)
        leaf = Category.objects.create(name="交互大屏", parent=middle)
        product = TempProduct.objects.create(name="临时大屏", target_category=leaf)

        snapshot = temp_product_out(product)

        self.assertEqual(snapshot["category_path"], ["合作设备", "显示设备", "交互大屏"])
        self.assertEqual(snapshot["primary_category_name"], "合作设备")

    def test_temp_product_search_matches_model_and_target_category_path(self):
        root = Category.objects.create(name="合作设备")
        middle = Category.objects.create(name="显示设备", parent=root)
        leaf = Category.objects.create(name="交互大屏", parent=middle)
        model_match = TempProduct.objects.create(name="临时商品一", model="MODEL-SEARCH", target_category=leaf)
        category_match = TempProduct.objects.create(name="临时商品二", target_category=leaf)

        model_response = temp_products(self.request("get", "/temp-products", {"keyword": "model-search"}))
        category_response = temp_products(self.request("get", "/temp-products", {"keyword": "显示设备"}))

        self.assertEqual(model_response.status_code, 200)
        self.assertEqual(category_response.status_code, 200)
        self.assertEqual(
            [row["id"] for row in self.response_json(model_response)["data"]],
            [model_match.id],
        )
        self.assertEqual(
            {row["id"] for row in self.response_json(category_response)["data"]},
            {model_match.id, category_match.id},
        )

    def test_temp_product_output_adapts_legacy_specs_and_image_list(self):
        product = TempProduct.objects.create(
            name="旧字段临时商品",
            specs=json.dumps({"尺寸": "1200mm", "材质": "钢制"}, ensure_ascii=False),
            image_url=json.dumps(["/maijie-mall-media/products/temp/one.jpg", "/maijie-mall-media/products/temp/two.jpg"]),
        )

        snapshot = temp_product_out(product)

        self.assertEqual(
            snapshot["archive_parameters"],
            [
                {"id": "1", "scheme": "尺寸：1200mm", "tender": "", "bid": ""},
                {"id": "2", "scheme": "材质：钢制", "tender": "", "bid": ""},
            ],
        )
        self.assertEqual(snapshot["image_urls"], [
            "/maijie-mall-media/products/temp/one.jpg",
            "/maijie-mall-media/products/temp/two.jpg",
        ])

    def test_formal_product_output_adapts_legacy_specs_parameters(self):
        product = Product.objects.create(
            name="旧字段正式商品",
            category=self.category,
            specs=json.dumps({"尺寸": "1200mm"}, ensure_ascii=False),
        )

        output = product_out(product, detail=True)

        self.assertEqual(
            output["archive_parameters"],
            [{"id": "1", "scheme": "尺寸：1200mm", "tender": "", "bid": ""}],
        )

    def review_ready_temp_payload(self, name):
        review_root, _ = Category.objects.get_or_create(
            name="自制设备",
            parent=None,
            defaults={"source_origin": "product_archive", "status": "active"},
        )
        review_middle, _ = Category.objects.get_or_create(
            name="审核测试二级分类",
            parent=review_root,
            defaults={"source_origin": "product_archive", "status": "active"},
        )
        review_leaf, _ = Category.objects.get_or_create(
            name="审核测试三级分类",
            parent=review_middle,
            defaults={"source_origin": "product_archive", "status": "active"},
        )
        mall_catalog, _ = ProductCatalog.objects.get_or_create(
            code="review-ready",
            defaults={"name": "审核测试类目"},
        )
        return {
            "name": name,
            "full_name": f"{name}完整名称",
            "kingdee_code": f"MALL-{name}",
            "brand": "迈杰",
            "model": "MJ-TEST",
            "lifecycle": "新产品",
            "category": review_leaf.name,
            "target_category_id": review_leaf.id,
            "target_mall_catalog_id": mall_catalog.id,
            "unit": "台",
            "guide_price": "500.00",
            "cost_price": "300.00",
            "image_url": json.dumps(["/maijie-mall-media/test-product.png"]),
            "archive_parameters": json.dumps([{
                "id": "1",
                "scheme": "型号：MJ-TEST",
                "tender": "型号：MJ-TEST",
                "bid": "型号：MJ-TEST",
            }]),
        }

    def test_default_permissions_and_roles_are_seeded(self):
        self.assertTrue(Permission.objects.filter(code="product.admin").exists())
        self.assertTrue(Permission.objects.filter(code="catalog.admin").exists())
        self.assertEqual(Permission.objects.get(code="cart.menu").name, "购物车")
        self.assertTrue(Role.objects.filter(code="salesperson").exists())
        self.assertTrue(Role.objects.filter(code="project_manager", status="active").exists())
        self.assertTrue(Role.objects.filter(code="solution_direct_importer", status="active").exists())
        self.assertFalse(Role.objects.get(code="manager").status == "active")
        self.assertFalse(Role.objects.get(code="viewer").status == "active")

        salesperson = set(Role.objects.get(code="salesperson").permissions.values_list("code", flat=True))
        product_manager = set(Role.objects.get(code="product_manager").permissions.values_list("code", flat=True))
        mall_admin = set(Role.objects.get(code="admin").permissions.values_list("code", flat=True))
        self.assertEqual(
            salesperson,
            {"mall.menu", "cart.menu", "opportunity.menu", "opportunity.edit", "solution.edit", "solution.export", "task.menu", "temp_product.edit"},
        )
        self.assertEqual(
            salesperson | {
                "product.admin", "product.cost.view", "product.purchase.view", "product.remark.view",
                "product.supplier.view", "temp_product.review",
            },
            product_manager,
        )
        self.assertEqual(mall_admin, set(Permission.objects.values_list("code", flat=True)))
        self.assertIn("solution.review", mall_admin)
        self.assertIn("system.menu", mall_admin)
        self.assertIn("catalog.admin", mall_admin)
        self.assertIn("audit.menu", mall_admin)
        self.assertIn("opportunity.delete", mall_admin)
        self.assertIn("temp_product.review", mall_admin)
        self.assertIn("solution.direct_import", mall_admin)
        self.assertEqual(
            set(Role.objects.get(code="solution_direct_importer").permissions.values_list("code", flat=True)),
            {"solution.direct_import"},
        )
        project_manager = set(Role.objects.get(code="project_manager").permissions.values_list("code", flat=True))
        self.assertIn("solution.review", project_manager)
        self.assertIn("temp_product.edit", project_manager)
        self.assertNotIn("system.menu", project_manager)

        from .api_utils import can_manage
        mall_admin_user = AppUser.objects.create(auth_user_id="scoped-mall-admin", name="商城管理员")
        mall_admin_user.roles.add(Role.objects.get(code="admin"))
        self.assertTrue(can_manage(mall_admin_user))

        product_manager_user = AppUser.objects.create(auth_user_id="product-manager", name="商品管理员")
        product_manager_user.roles.add(Role.objects.get(code="product_manager"))
        self.assertFalse(can_manage(product_manager_user))

    def test_product_manager_and_mall_admin_can_review_everyones_temp_products(self):
        creator = current_user(self.request("get", "/auth/me", user_id="temp-creator", admin=False))
        reviewer = current_user(self.request("get", "/auth/me", user_id="temp-reviewer", admin=False))
        reviewer.roles.add(Role.objects.get(code="product_manager"))
        mall_admin = current_user(self.request("get", "/auth/me", user_id="temp-mall-admin", admin=False))
        mall_admin.roles.add(Role.objects.get(code="admin"))
        item = TempProduct.objects.create(
            created_by=creator,
            conversion_requested_by=creator,
            conversion_status="pending",
            **self.review_ready_temp_payload("跨用户审核商品"),
        )
        create_conversion_request(item, creator)

        listed = temp_products(self.request("get", "/temp-products", user_id="temp-reviewer", admin=False))
        self.assertIn(item.id, [row["id"] for row in self.response_json(listed)["data"]])

        approved = temp_products(
            self.request("post", f"/temp-products/{item.id}/conversion-review/approve", {}, user_id="temp-reviewer", admin=False),
            product_id=item.id,
            action="conversion-approve",
        )
        self.assertEqual(approved.status_code, 201)

        second_item = TempProduct.objects.create(
            created_by=creator,
            conversion_requested_by=creator,
            conversion_status="pending",
            **self.review_ready_temp_payload("商城管理员审核商品"),
        )
        create_conversion_request(second_item, creator)
        admin_approved = temp_products(
            self.request("post", f"/temp-products/{second_item.id}/conversion-review/approve", {}, user_id="temp-mall-admin", admin=False),
            product_id=second_item.id,
            action="conversion-approve",
        )
        self.assertEqual(admin_approved.status_code, 201)

    def test_product_manager_keeps_salesperson_project_and_task_scope(self):
        owner = current_user(self.request("get", "/auth/me", user_id="scope-owner", admin=False))
        manager = current_user(self.request("get", "/auth/me", user_id="scope-product-manager", admin=False))
        manager.roles.add(Role.objects.get(code="product_manager"))
        opportunity = Opportunity.objects.create(name="他人的商机", customer_name="客户", owner=owner, created_by=owner)
        Task.objects.create(title="他人的任务", opportunity=opportunity, created_by=owner, assigned_to=owner)

        task_response = tasks(self.request("get", "/tasks", user_id="scope-product-manager", admin=False))
        self.assertEqual(self.response_json(task_response)["data"], [])

    def test_mall_catalog_writes_require_catalog_admin(self):
        catalog_admin = current_user(self.request("get", "/auth/me", user_id="catalog-admin", admin=False))
        catalog_admin.roles.add(Role.objects.get(code="admin"))
        catalog_permission = Permission.objects.get(code="catalog.admin")
        catalog_admin.roles.first().permissions.add(catalog_permission)

        allowed = catalogs(
            self.request("post", "/product-catalogs/maijie-mall/categories", {"name": "授权类目"}, user_id="catalog-admin", admin=False),
            mall_categories=True,
        )
        self.assertEqual(allowed.status_code, 201)

        product_manager = current_user(self.request("get", "/auth/me", user_id="catalog-product-manager", admin=False))
        product_manager.roles.add(Role.objects.get(code="product_manager"))
        denied = catalogs(
            self.request("post", "/product-catalogs/maijie-mall/categories", {"name": "越权类目"}, user_id="catalog-product-manager", admin=False),
            mall_categories=True,
        )
        self.assertEqual(denied.status_code, 403)

    def test_salesperson_can_upload_temp_product_image(self):
        user = current_user(self.request("get", "/auth/me", user_id="temp-uploader", admin=False))
        user.roles.add(Role.objects.get(code="salesperson"))
        request = self.factory.post(
            "/upload/product-image",
            {"file": SimpleUploadedFile("temp.png", b"png-data", content_type="image/png"), "product_id": "0"},
        )
        request.auth_user_id = "temp-uploader"
        request.auth_user_name = "临时商品上传人"
        request.auth_can_use_system_admin = False
        with tempfile.TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root, MEDIA_URL="/maijie-mall-media/"):
            response = upload(request, kind="product-image")
        self.assertEqual(response.status_code, 200)
        self.assertIn("/products/temp/", self.response_json(response)["data"]["url"])

    @patch("maijie_mall_api.views_sales._crm_visible_opportunity_ids")
    def test_project_users_can_read_audit_history_only_for_visible_opportunities(self, visible_ids):
        user = current_user(self.request("get", "/auth/me", user_id="history-user", admin=False))
        user.roles.add(Role.objects.get(code="salesperson"))
        visible = Opportunity.objects.create(name="可见商机", customer_name="客户甲", owner=user, created_by=user)
        hidden = Opportunity.objects.create(name="不可见商机", customer_name="客户乙", owner=user, created_by=user)
        AuditLog.objects.create(object_type="opportunity", object_id=visible.id, action="update", operator=user)
        visible_ids.return_value = [visible.id]

        allowed = audit_logs(self.request("get", "/audit-logs", {"opportunity_id": visible.id}, user_id="history-user", admin=False))
        denied = audit_logs(self.request("get", "/audit-logs", {"opportunity_id": hidden.id}, user_id="history-user", admin=False))
        self.assertEqual(allowed.status_code, 200)
        self.assertEqual(denied.status_code, 404)

    def test_product_sensitive_fields_follow_field_permissions(self):
        product = Product.objects.create(
            name="权限商品", category=self.category, cost_price="88.00", supplier="内部供应商",
            purchase_cycle="7天", internal_remark="内部备注",
        )
        salesperson = current_user(self.request("get", "/auth/me", user_id="field-sales", admin=False))
        salesperson.roles.add(Role.objects.get(code="salesperson"))
        mall_admin = current_user(self.request("get", "/auth/me", user_id="field-admin", admin=False))
        mall_admin.roles.add(Role.objects.get(code="admin"))

        sales_data = self.response_json(products(
            self.request("get", f"/products/{product.id}", user_id="field-sales", admin=False), product_id=product.id,
        ))["data"]
        admin_data = self.response_json(products(
            self.request("get", f"/products/{product.id}", user_id="field-admin", admin=False), product_id=product.id,
        ))["data"]
        self.assertNotIn("cost_price", sales_data)
        self.assertNotIn("supplier", sales_data)
        self.assertEqual(admin_data["cost_price"], 88.0)
        self.assertEqual(admin_data["supplier"], "内部供应商")
        self.assertEqual(admin_data["purchase_cycle"], "7天")
        self.assertEqual(admin_data["internal_remark"], "内部备注")

    def test_solution_save_creates_approved_current_version_without_review(self):
        owner = AppUser.objects.create(auth_user_id="solution-owner", name="方案作者", can_use_system_admin=True)
        opportunity = Opportunity.objects.create(name="版本商机", customer_name="版本客户", owner=owner)
        base = Solution.objects.create(
            opportunity=opportunity, name="初版方案", created_by=owner,
            review_status="approved", is_current=True,
        )
        line = SolutionItem.objects.create(
            solution=base, snapshot_json={"name": "智慧终端"}, quantity=1,
            unit_price="100.00", classroom_type="教室A",
        )

        saved = solutions(self.request("post", f"/solutions/{base.id}/versions", {
            "name": "协作方案",
            "discount": "0.92",
            "budget_price": "2000000",
            "change_description": "调整终端数量",
            "classroom_configs": {"教室A": {"count": 2}},
            "quote_units": ["迈杰", "优学"],
            "items": [{
                "lineage_key": str(line.lineage_key), "snapshot_json": {
                    "name": "智慧终端",
                    "quote_customization": {
                        "enabled": True,
                        "content": "面板增加校徽",
                        "attachments": [{"name": "校徽.pdf", "url": "/media/solutions/customization/test.pdf", "size": 128}],
                    },
                },
                "quantity": 3, "unit_price": "100.00", "discount": "1",
                "actual_factory_unit_price": "128.50", "dealer_margin_rate": "20",
                "budget_audit_margin_rate": "15",
                "classroom_type": "教室A",
            }],
        }, user_id=owner.auth_user_id), solution_id=base.id, action="versions")
        self.assertEqual(saved.status_code, 201)
        version_id = self.response_json(saved)["data"]["id"]
        version = Solution.objects.get(id=version_id)
        self.assertEqual(base.version_no, 0)
        self.assertEqual(version.version_no, 1)
        self.assertEqual(version.base_version_id, base.id)
        self.assertEqual(self.response_json(saved)["data"]["base_version_no"], 0)
        self.assertEqual(version.review_status, "approved")
        self.assertEqual(version.discount, Decimal("0.9200"))
        self.assertEqual(version.budget_price, Decimal("2000000.00"))
        self.assertTrue(version.is_current)
        self.assertIsNotNone(version.reviewed_at)
        self.assertEqual(version.review_comment, "保存后自动通过")
        self.assertEqual(version.quote_units, ["迈杰"])
        self.assertEqual(base.items.get().quantity, 1)
        self.assertEqual(version.items.get().quantity, 3)
        self.assertEqual(version.items.get().actual_factory_unit_price, Decimal("128.50"))
        self.assertEqual(self.response_json(saved)["data"]["items"][0]["actual_factory_unit_price"], 128.5)
        self.assertEqual(
            self.response_json(saved)["data"]["items"][0]["snapshot_json"]["quote_customization"]["content"],
            "面板增加校徽",
        )
        self.assertEqual(version.items.get().dealer_margin_rate, Decimal("20"))
        self.assertEqual(version.items.get().budget_audit_margin_rate, Decimal("15"))

        base.refresh_from_db()
        version.refresh_from_db()
        self.assertFalse(base.is_current)
        self.assertTrue(version.is_current)

        diff = solutions(
            self.request("get", f"/solutions/{version.id}/diff", user_id=owner.auth_user_id),
            solution_id=version.id, action="diff",
        )
        changes = self.response_json(diff)["data"]["changes"]
        self.assertTrue(any(change["field"].endswith(".quantity") for change in changes))

        deleted = solutions(
            self.request("delete", f"/solutions/{version.id}"),
            solution_id=version.id,
        )
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(Solution.objects.filter(repository_id=base.repository_id, is_deleted=True).count(), 2)

    def test_solution_working_drafts_are_private_and_cleared_for_version_author(self):
        owner = current_user(self.request("get", "/auth/me", user_id="draft-owner", admin=True))
        collaborator = current_user(self.request("get", "/auth/me", user_id="draft-collaborator", admin=True))
        opportunity = Opportunity.objects.create(name="自动保存商机", customer_name="客户", owner=owner)
        base = Solution.objects.create(
            opportunity=opportunity,
            name="自动保存方案", version_no=1,
            created_by=owner,
            review_status="approved",
            is_current=True,
        )
        payload = {
            "name": "工作中的方案",
            "remark": "自动保存内容",
            "items": [{"snapshot_json": {"name": "临时终端"}, "quantity": 2}],
            "extraClassrooms": [],
            "roomDiscounts": {},
            "roomCounts": {},
            "quoteUnits": ["迈杰"],
            "pricingVariables": {"factory": "salesMarginRate"},
            "pricingDirection": "reverse",
        }

        saved = solution_working_draft(
            self.request("put", f"/solutions/{base.id}/working-draft", payload, user_id="draft-owner"),
            solution_id=base.id,
        )
        self.assertEqual(saved.status_code, 200)
        owner_read = solution_working_draft(
            self.request("get", f"/solutions/{base.id}/working-draft", user_id="draft-owner"),
            solution_id=base.id,
        )
        collaborator_read = solution_working_draft(
            self.request("get", f"/solutions/{base.id}/working-draft", user_id="draft-collaborator"),
            solution_id=base.id,
        )
        self.assertEqual(self.response_json(owner_read)["data"]["payload"]["remark"], "自动保存内容")
        self.assertIsNone(self.response_json(collaborator_read)["data"])
        self.assertNotIn("pricingVariables", self.response_json(owner_read)["data"]["payload"])
        self.assertNotIn("pricingDirection", self.response_json(owner_read)["data"]["payload"])

        collaborator_payload = {**payload, "remark": "协作者自己的修改"}
        collaborator_saved = solution_working_draft(
            self.request("put", f"/solutions/{base.id}/working-draft", collaborator_payload, user_id="draft-collaborator"),
            solution_id=base.id,
        )
        self.assertEqual(collaborator_saved.status_code, 200)
        owner_read_again = solution_working_draft(
            self.request("get", f"/solutions/{base.id}/working-draft", user_id="draft-owner"),
            solution_id=base.id,
        )
        self.assertEqual(self.response_json(owner_read_again)["data"]["payload"]["remark"], "自动保存内容")
        self.assertEqual(SolutionWorkingDraft.objects.filter(solution=base).count(), 2)
        self.assertFalse(SolutionWorkingDraft.objects.filter(solution=base, is_shared=True).exists())

        version = solutions(self.request("post", f"/solutions/{base.id}/versions", {
            "name": "正式版本",
            "change_description": "确认自动保存内容",
            "discount": "0.967",
            "budget_price": "1200000.00",
            "classroom_configs": {},
            "quote_units": ["迈杰"],
            "items": [{
                "snapshot_json": {"name": "临时终端"},
                "quantity": 2,
                "unit_price": "100.00",
                "a1_unit_price": "60.00",
                "dealer_unit_price": "100.00",
                "actual_factory_unit_price": "90.00",
                "dealer_margin_rate": "10.00",
                "budget_audit_margin_rate": "5.00",
                "bid_unit_price": "100.00",
            }],
        }, user_id="draft-owner"), solution_id=base.id, action="versions")
        self.assertEqual(version.status_code, 201)
        saved_version = Solution.objects.get(pk=self.response_json(version)["data"]["id"])
        saved_item = saved_version.items.get()
        self.assertEqual(saved_version.discount, Decimal("0.967"))
        self.assertEqual(saved_version.budget_price, Decimal("1200000.00"))
        self.assertEqual(saved_version.quote_units, ["迈杰"])
        self.assertEqual(saved_item.quantity, 2)
        self.assertEqual(saved_item.actual_factory_unit_price, Decimal("90.00"))
        self.assertEqual(saved_item.dealer_margin_rate, Decimal("10.00"))
        self.assertEqual(saved_item.budget_audit_margin_rate, Decimal("5.00"))
        self.assertFalse(SolutionWorkingDraft.objects.filter(solution=base, user=owner).exists())
        self.assertTrue(SolutionWorkingDraft.objects.filter(solution=base, user=collaborator).exists())

    def test_solution_review_requires_project_manager_permission(self):
        author = AppUser.objects.create(auth_user_id="review-author", name="作者")
        opportunity = Opportunity.objects.create(name="审核商机", customer_name="审核客户", owner=author)
        version = Solution.objects.create(
            opportunity=opportunity, name="待审核方案", created_by=author,
            version_no=1, review_status="pending", submitted_by=author, submitted_at=timezone.now(),
        )
        denied = solutions(
            self.request("post", f"/solutions/{version.id}/review", {"decision": "approve"}, user_id="ordinary", admin=False),
            solution_id=version.id, action="review",
        )
        self.assertEqual(denied.status_code, 403)

        manager = current_user(self.request("get", "/auth/me", user_id="project-manager", admin=False))
        manager.roles.add(Role.objects.get(code="project_manager"))
        approved = solutions(
            self.request("post", f"/solutions/{version.id}/review", {"decision": "approve"}, user_id="project-manager", admin=False),
            solution_id=version.id, action="review",
        )
        self.assertEqual(approved.status_code, 200)

        admin_version = Solution.objects.create(
            opportunity=opportunity, name="商城管理员待审核方案", created_by=author,
            version_no=1, review_status="pending", submitted_by=author, submitted_at=timezone.now(),
        )
        mall_admin = current_user(self.request("get", "/auth/me", user_id="mall-admin", admin=False))
        mall_admin.roles.add(Role.objects.get(code="admin"))
        admin_approved = solutions(
            self.request("post", f"/solutions/{admin_version.id}/review", {"decision": "approve"}, user_id="mall-admin", admin=False),
            solution_id=admin_version.id, action="review",
        )
        self.assertEqual(admin_approved.status_code, 200)

    def test_solution_review_rechecks_status_after_locking(self):
        reviewer = current_user(self.request("get", "/auth/me", user_id="concurrent-reviewer"))
        opportunity = Opportunity.objects.create(name="并发审核商机", customer_name="测试客户", owner=reviewer)
        version = Solution.objects.create(
            opportunity=opportunity,
            name="并发审核方案",
            created_by=reviewer,
            version_no=1, review_status="pending",
        )
        locked_version = Solution.objects.get(id=version.id)
        locked_version.review_status = "approved"
        locked_version.is_current = True

        with patch("maijie_mall_api.views_sales._crm_visible_solutions", return_value=Solution.objects.filter(id=version.id)):
            with patch("maijie_mall_api.views_sales.Solution.objects.select_for_update") as select_for_update:
                select_for_update.return_value.get.return_value = locked_version
                response = solutions(
                    self.request("post", f"/solutions/{version.id}/review", {"decision": "reject", "comment": "重复审核"}),
                    solution_id=version.id,
                    action="review",
                )

        self.assertEqual(response.status_code, 409)

    def test_solution_version_history_shows_approved_and_own_versions_only(self):
        owner = current_user(self.request("get", "/auth/me", user_id="version-owner"))
        other = current_user(self.request("get", "/auth/me", user_id="version-other"))
        opportunity = Opportunity.objects.create(name="版本可见性商机", customer_name="测试客户", owner=owner)
        base = Solution.objects.create(
            opportunity=opportunity, name="初始基线", created_by=owner,
            version_no=0, review_status="approved", is_current=False,
        )
        approved = Solution.objects.create(
            opportunity=opportunity, repository_id=base.repository_id, base_version=base,
            name="已通过版本", created_by=other, version_no=1, review_status="approved", is_current=True,
        )
        own_pending = Solution.objects.create(
            opportunity=opportunity, repository_id=base.repository_id, base_version=approved,
            name="我的待审核版本", created_by=owner, version_no=2, review_status="pending",
        )
        other_pending = Solution.objects.create(
            opportunity=opportunity, repository_id=base.repository_id, base_version=approved,
            name="他人的待审核版本", created_by=other, version_no=3, review_status="pending",
        )
        own_rejected = Solution.objects.create(
            opportunity=opportunity, repository_id=base.repository_id, base_version=approved,
            name="我的驳回版本", created_by=owner, version_no=4, review_status="rejected",
        )

        response = solutions(
            self.request("get", f"/solutions/{approved.id}/versions", user_id="version-owner"),
            solution_id=approved.id,
            action="versions",
        )
        self.assertEqual(response.status_code, 200)
        visible_ids = [row["id"] for row in self.response_json(response)["data"]]
        self.assertEqual(visible_ids, [own_rejected.id, own_pending.id, approved.id])
        self.assertNotIn(base.id, visible_ids)
        self.assertNotIn(other_pending.id, visible_ids)

    def test_solution_creator_can_delete_own_solution_but_other_salesperson_cannot(self):
        salesperson = current_user(self.request("get", "/auth/me", user_id="solution-sales", admin=False))
        salesperson.roles.add(Role.objects.get(code="salesperson"))
        opportunity = Opportunity.objects.create(
            name="删除权限商机", customer_name="测试客户", owner=salesperson, created_by=salesperson,
        )
        solution = Solution.objects.create(opportunity=opportunity, name="防误删方案", created_by=salesperson)

        with patch(
            "maijie_mall_api.views_sales._crm_visible_solutions",
            return_value=Solution.objects.filter(pk=solution.pk),
        ):
            allowed = solutions(
                self.request("delete", f"/solutions/{solution.id}", user_id="solution-sales", admin=False),
                solution_id=solution.id,
            )
        self.assertEqual(allowed.status_code, 200)
        solution.refresh_from_db()
        self.assertTrue(solution.is_deleted)

        other = current_user(self.request("get", "/auth/me", user_id="solution-other", admin=False))
        other_opportunity = Opportunity.objects.create(
            name="删除权限商机2", customer_name="测试客户", owner=other, created_by=other,
        )
        other_base = Solution.objects.create(
            opportunity=other_opportunity, name="他人方案草稿", created_by=other,
        )
        other_solution = Solution.objects.create(
            opportunity=other_opportunity,
            repository_id=other_base.repository_id,
            base_version=other_base,
            name="他人方案",
            created_by=other,
            version_no=1,
            review_status="approved",
            is_current=True,
        )
        with patch(
            "maijie_mall_api.views_sales._crm_visible_solutions",
            return_value=Solution.objects.filter(pk=other_solution.pk),
        ):
            denied = solutions(
                self.request("delete", f"/solutions/{other_solution.id}", user_id="solution-sales", admin=False),
                solution_id=other_solution.id,
            )
        self.assertEqual(denied.status_code, 403)
        other_solution.refresh_from_db()
        self.assertFalse(other_solution.is_deleted)

        manager = current_user(self.request("get", "/auth/me", user_id="solution-manager", admin=False))
        manager.roles.add(Role.objects.get(code="project_manager"))
        allowed = solutions(
            self.request("delete", f"/solutions/{other_solution.id}", user_id="solution-manager", admin=False),
            solution_id=other_solution.id,
        )
        self.assertEqual(allowed.status_code, 200)
        other_solution.refresh_from_db()
        self.assertTrue(other_solution.is_deleted)

    def test_product_and_cart_are_user_scoped(self):
        product = Product.objects.create(
            name="智慧讲台", sku="MJ-001", category=self.category,
            guide_price="1200", cost_price="800", status="active",
        )
        product_id = product.id

        first = cart_items(self.request("post", "/cart-items", {
            "product_id": product_id,
            "quantity": 2,
            "snapshot_json": {"customization": {"summary": "校徽定制"}},
        }, admin=False))
        self.assertEqual(first.status_code, 201)
        self.assertEqual(
            self.response_json(first)["data"]["snapshot_json"]["customization"]["summary"],
            "校徽定制",
        )
        first_cart = cart_items(self.request("get", "/cart-items", user_id="u-001", admin=False))
        second_cart = cart_items(self.request("get", "/cart-items", user_id="u-002", admin=False))
        self.assertEqual(self.response_json(first_cart)["data"]["total_count"], 2)
        self.assertEqual(self.response_json(second_cart)["data"]["total_count"], 0)

        item_id = self.response_json(first)["data"]["id"]
        cross_user_update = cart_items(self.request(
            "put", f"/cart-items/{item_id}", {"quantity": 99}, user_id="u-002", admin=True,
        ), item_id=item_id)
        self.assertEqual(cross_user_update.status_code, 404)

        cart_items(self.request(
            "delete", f"/cart-items/{item_id}", user_id="u-002", admin=True,
        ), item_id=item_id)
        owner_cart = cart_items(self.request("get", "/cart-items", user_id="u-001", admin=False))
        self.assertEqual(self.response_json(owner_cart)["data"]["total_count"], 2)

    def test_price_display_preference_is_personal_and_does_not_replace_cart_business_price(self):
        product = Product.objects.create(
            name="个人显示价商品",
            category=self.category,
            status="active",
            guide_price="300.00",
            a1_price="100.00",
            market_reference_price="240.00",
            dealer_price="180.00",
            salesperson_price="150.00",
        )
        price_password = self.unlock_price_settings("price-user")
        saved = mall_price_preference(self.request("put", "/mall-price-preference", {
            "access_password": price_password,
            "price_type": "salesperson",
            "adjustments": {
                "market_reference": 0,
                "budget": 0,
                "dealer": 0,
                "salesperson": -50,
            },
        }, user_id="price-user", admin=False))
        self.assertEqual(saved.status_code, 200, self.response_json(saved))
        self.assertTrue(self.response_json(saved)["data"]["configured"])

        listed = products(self.request("get", "/products", {
            "status": "active", "mall_visible": "true", "page_size": 100,
        }, user_id="price-user", admin=False))
        row = next(item for item in self.response_json(listed)["data"]["items"] if item["id"] == product.id)
        self.assertEqual(row["display_price"], 100.0)
        self.assertTrue(row["display_price_floor_applied"])
        self.assertEqual(row["solution_price_override"]["field"], "actual_factory_unit_price")

        other = products(self.request("get", "/products", {
            "status": "active", "mall_visible": "true", "page_size": 100,
        }, user_id="other-price-user", admin=False))
        other_row = next(item for item in self.response_json(other)["data"]["items"] if item["id"] == product.id)
        self.assertEqual(other_row["display_price"], 240.0)
        self.assertIsNone(other_row["solution_price_override"])

        added = cart_items(self.request("post", "/cart-items", {
            "product_id": product.id,
            "quantity": 2,
            "unit_price": 300,
        }, user_id="price-user", admin=False))
        cart_row = self.response_json(added)["data"]
        self.assertEqual(cart_row["unit_price"], 300.0)
        self.assertEqual(cart_row["display_price"], 100.0)
        self.assertEqual(cart_row["display_subtotal"], 200.0)
        self.assertEqual(CartItem.objects.get(pk=cart_row["id"]).unit_price, Decimal("300.00"))

    def test_price_display_preference_rejects_non_finite_adjustment(self):
        price_password = self.unlock_price_settings("invalid-price-user")
        response = mall_price_preference(self.request("put", "/mall-price-preference", {
            "access_password": price_password,
            "price_type": "dealer",
            "adjustments": {
                "market_reference": 0,
                "budget": 0,
                "dealer": "NaN",
                "salesperson": 0,
            },
        }, user_id="invalid-price-user", admin=False))

        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.response_json(response)["code"], "INVALID_PRICE_ADJUSTMENT")
        self.assertFalse(MallPricePreference.objects.filter(user__auth_user_id="invalid-price-user").exists())

    def test_ordinary_price_settings_need_no_password_and_preserve_adjustments(self):
        # Ordinary settings must work even before an administrator sets a password.
        first = mall_price_preference(self.request("put", "/mall-price-preference", {
            "price_type": "budget", "display_durations_minutes": {"budget": 27},
        }, user_id="direct-price-user", admin=False))
        self.assertEqual(first.status_code, 200, self.response_json(first))
        self.assertNotIn("adjustments", self.response_json(first)["data"])
        preference = MallPricePreference.objects.get(user__auth_user_id="direct-price-user")
        preference.budget_adjustment = Decimal("12.50")
        preference.a1_adjustment = Decimal("-7.00")
        preference.save()
        for price_type in ("market_reference", "budget", "dealer", "salesperson"):
            with self.subTest(price_type=price_type):
                saved = mall_price_preference(self.request("put", "/mall-price-preference", {
                    "price_type": price_type, "display_durations_minutes": {"dealer": 42},
                }, user_id="direct-price-user", admin=False))
                self.assertEqual(saved.status_code, 200, self.response_json(saved))
                self.assertNotIn("adjustments", self.response_json(saved)["data"])
                preference.refresh_from_db()
                self.assertEqual(preference.budget_adjustment, Decimal("12.50"))
                self.assertEqual(preference.a1_adjustment, Decimal("-7.00"))
                self.assertEqual(preference.display_durations_minutes["budget"], 27)
                self.assertEqual(preference.display_durations_minutes["dealer"], 42)
        other = mall_price_preference(self.request("get", "/mall-price-preference", user_id="other-direct-user", admin=False))
        self.assertEqual(self.response_json(other)["data"]["price_type"], "market_reference")
        self.assertFalse(self.response_json(other)["data"]["configured"])

    def test_a1_and_adjustments_still_require_password_on_every_write(self):
        self.unlock_price_settings("protected-direct-user")
        for payload in ({"price_type": "a1"}, {"price_type": "budget", "adjustments": {}},
                        {"price_type": "dealer", "adjustments": {"dealer": 8}}):
            for password in (None, "wrong-password"):
                with self.subTest(payload=payload, password=password):
                    denied = mall_price_preference(self.request("put", "/mall-price-preference", {
                        **payload, "access_password": password,
                    }, user_id="protected-direct-user", admin=False))
                    self.assertEqual(denied.status_code, 403, self.response_json(denied))
                    self.assertEqual(self.response_json(denied)["code"], "INVALID_PRICE_SETTINGS_PASSWORD")
        self.assertFalse(MallPricePreference.objects.filter(user__auth_user_id="protected-direct-user").exists())

    def test_price_adjustment_password_is_required_each_time(self):
        locked = mall_price_preference(self.request(
            "get", "/mall-price-preference", user_id="protected-price-user", admin=False,
        ))
        summary = mall_price_preference(self.request(
            "get", "/mall-price-preference", {"summary": "1"},
            user_id="protected-price-user", admin=False,
        ))
        self.assertEqual(locked.status_code, 200)
        self.assertNotIn("adjustments", self.response_json(locked)["data"])
        self.assertEqual(summary.status_code, 200)
        self.assertNotIn("adjustments", self.response_json(summary)["data"])

        denied_setting = mall_price_password_setting(self.request(
            "get", "/mall-price-password-setting", user_id="protected-price-user", admin=False,
        ))
        self.assertEqual(denied_setting.status_code, 403)

        configured = mall_price_password_setting(self.request(
            "put", "/mall-price-password-setting", {"password": "shared-secret"},
        ))
        self.assertEqual(configured.status_code, 200, self.response_json(configured))
        configured_data = self.response_json(configured)["data"]
        self.assertEqual(configured_data["password"], "shared-secret")
        self.assertTrue(configured_data["password_available"])
        self.assertEqual(configured["Cache-Control"], "no-store")
        access_setting = MallPriceAccessSetting.objects.get(key="default")
        self.assertNotIn("shared-secret", access_setting.encrypted_password)
        self.assertTrue(check_password("shared-secret", access_setting.password_hash))

        displayed = mall_price_password_setting(self.request(
            "get", "/mall-price-password-setting",
        ))
        self.assertEqual(displayed.status_code, 200, self.response_json(displayed))
        self.assertEqual(self.response_json(displayed)["data"]["password"], "shared-secret")
        self.assertEqual(displayed["Cache-Control"], "no-store")

        wrong = mall_price_access(self.request(
            "post", "/mall-price-access", {"password": "wrong-secret"},
            user_id="protected-price-user", admin=False,
        ))
        self.assertEqual(wrong.status_code, 403)
        self.assertEqual(self.response_json(wrong)["code"], "INVALID_PRICE_SETTINGS_PASSWORD")

        verified = mall_price_access(self.request(
            "post", "/mall-price-access", {"password": "shared-secret"},
            user_id="protected-price-user", admin=False,
        ))
        self.assertEqual(verified.status_code, 200)
        self.assertFalse(self.response_json(verified)["data"]["unlocked"])
        self.assertIn("preference", self.response_json(verified)["data"])
        self.assertFalse(MallPricePreference.objects.filter(user__auth_user_id="protected-price-user").exists())
        details = mall_price_preference(self.request(
            "get", "/mall-price-preference", user_id="protected-price-user", admin=False,
        ))
        self.assertEqual(details.status_code, 200)
        self.assertNotIn("adjustments", self.response_json(details)["data"])

        saved = mall_price_preference(self.request(
            "put", "/mall-price-preference", {
                "access_password": "shared-secret",
                "price_type": "dealer",
                "adjustments": {"dealer": 5},
            }, user_id="protected-price-user", admin=False,
        ))
        self.assertEqual(saved.status_code, 200, self.response_json(saved))
        preference = MallPricePreference.objects.get(user__auth_user_id="protected-price-user")
        self.assertEqual(preference.price_type, "dealer")

        changed = mall_price_password_setting(self.request(
            "put", "/mall-price-password-setting", {"password": "new-shared-secret"},
        ))
        self.assertEqual(changed.status_code, 200, self.response_json(changed))
        invalidated = mall_price_access(self.request(
            "get", "/mall-price-access", user_id="protected-price-user", admin=False,
        ))
        self.assertFalse(self.response_json(invalidated)["data"]["unlocked"])
        renewed = mall_price_access(self.request(
            "post", "/mall-price-access", {"password": "new-shared-secret"},
            user_id="protected-price-user", admin=False,
        ))
        self.assertEqual(renewed.status_code, 200)

    def test_legacy_price_password_requires_one_reset_before_it_can_be_displayed(self):
        MallPriceAccessSetting.objects.create(
            key="default",
            password_hash=make_password("legacy-secret"),
        )

        response = mall_price_password_setting(self.request(
            "get", "/mall-price-password-setting",
        ))

        self.assertEqual(response.status_code, 200, self.response_json(response))
        data = self.response_json(response)["data"]
        self.assertTrue(data["configured"])
        self.assertFalse(data["password_available"])
        self.assertEqual(data["password"], "")
        self.assertEqual(response["Cache-Control"], "no-store")

    def test_a1_price_can_be_selected_and_temporary_prices_expire_to_media_price(self):
        product = Product.objects.create(
            name="A1显示价商品",
            category=self.category,
            status="active",
            guide_price="300.00",
            a1_price="100.00",
            market_reference_price="240.00",
        )
        price_password = self.unlock_price_settings("a1-price-user")
        saved = mall_price_preference(self.request("put", "/mall-price-preference", {
            "access_password": price_password,
            "price_type": "a1",
            "display_durations_minutes": {
                "budget": 7,
                "dealer": 8,
                "salesperson": 9,
                "a1": 11,
            },
            "adjustments": {
                "market_reference": 0,
                "budget": 0,
                "dealer": 0,
                "salesperson": 0,
                "a1": 10,
            },
        }, user_id="a1-price-user", admin=False))
        saved_data = self.response_json(saved)["data"]
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved_data["price_label"], "A1价格")
        self.assertEqual(saved_data["display_duration_minutes"], 11)
        self.assertEqual(saved_data["display_durations_minutes"]["budget"], 7)
        self.assertEqual(saved_data["display_durations_minutes"]["a1"], 11)
        self.assertIsNotNone(saved_data["display_expires_at"])

        listed = products(self.request("get", "/products", {
            "status": "active", "mall_visible": "true", "page_size": 100,
        }, user_id="a1-price-user", admin=False))
        row = next(item for item in self.response_json(listed)["data"]["items"] if item["id"] == product.id)
        self.assertEqual(row["display_price"], 110.0)
        self.assertEqual(row["display_price_label"], "A1价格")
        self.assertIsNone(row["solution_price_override"])

        preference = MallPricePreference.objects.get(user__auth_user_id="a1-price-user")
        preference.display_expires_at = timezone.now() - timedelta(seconds=1)
        preference.save(update_fields=["display_expires_at", "updated_at"])
        summary = mall_price_preference(self.request(
            "get", "/mall-price-preference", {"summary": "1"},
            user_id="a1-price-user", admin=False,
        ))
        self.assertEqual(self.response_json(summary)["data"]["price_type"], "market_reference")
        self.assertIsNone(self.response_json(summary)["data"]["display_expires_at"])

        listed = products(self.request("get", "/products", {
            "status": "active", "mall_visible": "true", "page_size": 100,
        }, user_id="a1-price-user", admin=False))
        row = next(item for item in self.response_json(listed)["data"]["items"] if item["id"] == product.id)
        self.assertEqual(row["display_price"], 240.0)
        self.assertEqual(row["display_price_label"], "媒体价格")

    def test_budget_price_uses_its_own_display_duration(self):
        product = Product.objects.create(
            name="预算显示价商品",
            category=self.category,
            status="active",
            guide_price="300.00",
            a1_price="100.00",
            budget_price="180.00",
            market_reference_price="240.00",
        )
        price_password = self.unlock_price_settings("budget-price-user")
        saved = mall_price_preference(self.request("put", "/mall-price-preference", {
            "access_password": price_password,
            "price_type": "budget",
            "display_durations_minutes": {
                "budget": 3,
                "dealer": 20,
                "salesperson": 30,
                "a1": 40,
            },
            "adjustments": {"budget": 0},
        }, user_id="budget-price-user", admin=False))
        self.assertEqual(saved.status_code, 200, self.response_json(saved))
        saved_data = self.response_json(saved)["data"]
        self.assertEqual(saved_data["display_duration_minutes"], 3)
        self.assertEqual(saved_data["display_durations_minutes"]["dealer"], 20)

        listed = products(self.request("get", "/products", {
            "status": "active", "mall_visible": "true", "page_size": 100,
        }, user_id="budget-price-user", admin=False))
        row = next(item for item in self.response_json(listed)["data"]["items"] if item["id"] == product.id)
        self.assertEqual(row["display_price"], 180.0)
        self.assertEqual(row["display_price_label"], "预算价")

        preference = MallPricePreference.objects.get(user__auth_user_id="budget-price-user")
        self.assertGreater(preference.display_expires_at, timezone.now() + timedelta(minutes=2))
        preference.display_expires_at = timezone.now() - timedelta(seconds=1)
        preference.save(update_fields=["display_expires_at", "updated_at"])
        summary = mall_price_preference(self.request(
            "get", "/mall-price-preference", {"summary": "1"},
            user_id="budget-price-user", admin=False,
        ))
        self.assertEqual(self.response_json(summary)["data"]["price_type"], "market_reference")

    def test_mall_solution_context_applies_only_explicit_business_price_preferences(self):
        owner = current_user(self.request("get", "/auth/me", user_id="mall-price-solution-owner"))
        owner.roles.add(Role.objects.get(code="salesperson"))
        opportunity = Opportunity.objects.create(
            name="商城带价方案商机",
            customer_name="商城带价客户",
            owner=owner,
            created_by=owner,
            order_type="产品销售",
        )
        solution = Solution.objects.create(
            opportunity=opportunity,
            name="商城带价方案",
            created_by=owner,
        )
        product = Product.objects.create(
            name="商城带价商品",
            category=self.category,
            status="active",
            guide_price="300.00",
            a1_price="100.00",
            salesperson_price="150.00",
            dealer_price="220.00",
            market_reference_price="280.00",
        )
        MallPricePreference.objects.create(
            user=owner,
            price_type="salesperson",
            salesperson_adjustment=Decimal("10.00"),
            display_expires_at=timezone.now() + timedelta(minutes=10),
        )

        with patch(
            "maijie_mall_api.views_sales._crm_visible_solutions",
            return_value=Solution.objects.filter(pk=solution.pk),
        ):
            response = solution_items(self.request("post", "/solution-items", {
                "solution_id": solution.id,
                "product_id": product.id,
                "quantity": 1,
                "unit_price": 300,
                "mall_price_context": True,
            }, user_id=owner.auth_user_id))
        self.assertEqual(response.status_code, 201, self.response_json(response))
        item = solution.items.get()
        self.assertEqual(item.actual_factory_unit_price, Decimal("165.00"))
        self.assertEqual(item.dealer_unit_price, Decimal("220.00"))
        self.assertEqual(item.snapshot_json["mall_solution_price_source"]["price_type"], "salesperson")

    def test_mall_solution_context_keeps_default_and_non_business_tiers_on_existing_prices(self):
        owner = current_user(self.request("get", "/auth/me", user_id="mall-default-price-owner"))
        owner.roles.add(Role.objects.get(code="salesperson"))
        opportunity = Opportunity.objects.create(
            name="商城默认价方案商机",
            customer_name="商城默认价客户",
            owner=owner,
            created_by=owner,
            order_type="产品销售",
        )
        solution = Solution.objects.create(opportunity=opportunity, name="商城默认价方案", created_by=owner)
        product = Product.objects.create(
            name="商城默认价商品",
            category=self.category,
            status="active",
            guide_price="300.00",
            a1_price="100.00",
            salesperson_price="150.00",
            dealer_price="220.00",
            market_reference_price="280.00",
        )

        with patch(
            "maijie_mall_api.views_sales._crm_visible_solutions",
            return_value=Solution.objects.filter(pk=solution.pk),
        ):
            response = solution_items(self.request("post", "/solution-items", {
                "solution_id": solution.id,
                "product_id": product.id,
                "quantity": 1,
                "unit_price": 300,
                "mall_price_context": True,
            }, user_id=owner.auth_user_id))
        self.assertEqual(response.status_code, 201, self.response_json(response))
        default_item = solution.items.get()
        self.assertEqual(default_item.actual_factory_unit_price, Decimal("150.00"))
        self.assertEqual(default_item.dealer_unit_price, Decimal("220.00"))
        self.assertNotIn("mall_solution_price_source", default_item.snapshot_json)

        default_item.delete()
        MallPricePreference.objects.create(
            user=owner,
            price_type="budget",
            budget_adjustment=Decimal("20.00"),
        )
        with patch(
            "maijie_mall_api.views_sales._crm_visible_solutions",
            return_value=Solution.objects.filter(pk=solution.pk),
        ):
            response = solution_items(self.request("post", "/solution-items", {
                "solution_id": solution.id,
                "product_id": product.id,
                "quantity": 1,
                "unit_price": 300,
                "mall_price_context": True,
            }, user_id=owner.auth_user_id))
        self.assertEqual(response.status_code, 201, self.response_json(response))
        budget_item = solution.items.get()
        self.assertEqual(budget_item.actual_factory_unit_price, Decimal("150.00"))
        self.assertEqual(budget_item.dealer_unit_price, Decimal("220.00"))
        self.assertNotIn("mall_solution_price_source", budget_item.snapshot_json)

    def test_missing_selected_business_tier_falls_back_only_for_mall_display(self):
        owner = current_user(self.request("get", "/auth/me", user_id="mall-missing-price-owner"))
        owner.roles.add(Role.objects.get(code="salesperson"))
        opportunity = Opportunity.objects.create(
            name="商城缺失价格商机",
            customer_name="商城缺失价格客户",
            owner=owner,
            created_by=owner,
            order_type="产品销售",
        )
        solution = Solution.objects.create(opportunity=opportunity, name="商城缺失价格方案", created_by=owner)
        product = Product.objects.create(
            name="商城缺失业务员价商品",
            category=self.category,
            status="active",
            guide_price="300.00",
            a1_price="100.00",
            salesperson_price=None,
            dealer_price="220.00",
            market_reference_price="280.00",
        )
        MallPricePreference.objects.create(
            user=owner,
            price_type="salesperson",
            salesperson_adjustment=Decimal("10.00"),
            display_expires_at=timezone.now() + timedelta(minutes=10),
        )

        listed = products(self.request("get", "/products", {
            "status": "active", "mall_visible": "true", "page_size": 100,
        }, user_id=owner.auth_user_id, admin=False))
        row = next(item for item in self.response_json(listed)["data"]["items"] if item["id"] == product.id)
        self.assertEqual(row["display_price"], 330.0)
        self.assertEqual(row["display_price_label"], "指导价")
        self.assertIsNone(row["solution_price_override"])

        with patch(
            "maijie_mall_api.views_sales._crm_visible_solutions",
            return_value=Solution.objects.filter(pk=solution.pk),
        ):
            response = solution_items(self.request("post", "/solution-items", {
                "solution_id": solution.id,
                "product_id": product.id,
                "quantity": 1,
                "unit_price": 300,
                "mall_price_context": True,
            }, user_id=owner.auth_user_id))
        self.assertEqual(response.status_code, 201, self.response_json(response))
        item = solution.items.get()
        self.assertEqual(item.actual_factory_unit_price, Decimal("100.00"))
        self.assertEqual(item.dealer_unit_price, Decimal("220.00"))
        self.assertNotIn("mall_solution_price_source", item.snapshot_json)

    def test_cart_keeps_different_direct_customizations_as_separate_lines(self):
        product = Product.objects.create(
            name="可定制商品",
            sku="CUSTOM-001",
            category=self.category,
            guide_price="100",
            status="active",
        )
        standard = cart_items(self.request("post", "/cart-items", {
            "product_id": product.id,
            "quantity": 1,
        }, user_id="custom-cart-user", admin=False))
        first = cart_items(self.request("post", "/cart-items", {
            "product_id": product.id,
            "quantity": 1,
            "snapshot_json": {
                "quote_customization": {"enabled": True, "content": "蓝色边框", "attachments": []},
            },
        }, user_id="custom-cart-user", admin=False))
        merged = cart_items(self.request("post", "/cart-items", {
            "product_id": product.id,
            "quantity": 1,
            "snapshot_json": {
                "quote_customization": {"enabled": True, "content": "蓝色边框", "attachments": []},
            },
        }, user_id="custom-cart-user", admin=False))
        second = cart_items(self.request("post", "/cart-items", {
            "product_id": product.id,
            "quantity": 1,
            "snapshot_json": {
                "quote_customization": {"enabled": True, "content": "红色边框", "attachments": []},
            },
        }, user_id="custom-cart-user", admin=False))

        self.assertEqual(standard.status_code, 201)
        self.assertEqual(first.status_code, 201)
        self.assertEqual(merged.status_code, 201)
        self.assertEqual(second.status_code, 201)
        listed = cart_items(self.request("get", "/cart-items", user_id="custom-cart-user", admin=False))
        rows = self.response_json(listed)["data"]["items"]
        self.assertEqual(len(rows), 3)
        self.assertEqual(sum(row["quantity"] for row in rows), 4)
        custom_contents = sorted(
            row["snapshot_json"]["quote_customization"]["content"]
            for row in rows if row["snapshot_json"].get("quote_customization")
        )
        self.assertEqual(custom_contents, ["红色边框", "蓝色边框"])

    @patch("maijie_mall_api.views_sales.fetch_crm_customers")
    @patch("maijie_mall_api.views_sales.sync_crm_opportunities")
    def test_project_customers_and_opportunities_are_scoped_by_crm(self, sync_opportunities, fetch_customers):
        source = Opportunity.objects.create(
            source_opportunity_id="opp-crm-1",
            source_customer_id="cust-crm-1",
            name="CRM 商机",
            customer_name="CRM 客户",
            owner=current_user(self.request("get", "/customers")),
        )
        Opportunity.objects.create(
            name="商城旧商机",
            customer_name="商城旧客户",
            owner=source.owner,
        )
        sync_opportunities.return_value = [source.id]
        fetch_customers.return_value = [{"id": "cust-crm-1", "name": "CRM 客户", "latest": "2026-07-29"}]

        customer_response = customers(self.request("get", "/customers"))
        opportunity_response = opportunities(self.request("get", "/opportunities", admin=False))

        self.assertEqual(self.response_json(customer_response)["data"][0]["name"], "CRM 客户")
        opportunity_items = self.response_json(opportunity_response)["data"]["items"]
        self.assertEqual([item["name"] for item in opportunity_items], ["CRM 商机"])
        self.assertEqual(opportunity_items[0]["source_opportunity_id"], "opp-crm-1")

    @patch("maijie_mall_api.views_sales.fetch_crm_opportunity_detail")
    @patch("maijie_mall_api.views_sales.sync_crm_opportunities")
    def test_crm_opportunity_detail_returns_live_crm_project_data(self, sync_opportunities, fetch_detail):
        owner = current_user(self.request("get", "/auth/me", user_id="crm-detail-owner", admin=False))
        opportunity = Opportunity.objects.create(
            source_opportunity_id="crm-detail-opportunity",
            name="商城快照名称",
            customer_name="商城快照客户",
            owner=owner,
        )
        sync_opportunities.return_value = [opportunity.id]
        fetch_detail.return_value = {
            "item": {"id": "crm-detail-opportunity", "name": "CRM 最新名称"},
            "integrators": [{"id": "dealer-1"}],
            "competitors": [{"id": "competitor-1"}],
            "contacts": [{"id": "contact-1"}],
            "source": "crm",
        }

        response = opportunities(self.request(
            "get", f"/opportunities/{opportunity.id}", user_id=owner.auth_user_id, admin=False,
        ), opportunity.id)
        detail = self.response_json(response)["data"]["crm_detail"]

        self.assertEqual(detail["item"]["name"], "CRM 最新名称")
        self.assertEqual(detail["integrators"], [{"id": "dealer-1"}])
        fetch_detail.assert_called_once()

    @patch("maijie_mall_api.views_sales.fetch_crm_opportunity_detail")
    @patch("maijie_mall_api.views_sales.sync_crm_opportunities")
    def test_crm_opportunity_detail_falls_back_to_snapshot(self, sync_opportunities, fetch_detail):
        owner = current_user(self.request("get", "/auth/me", user_id="crm-fallback-owner", admin=False))
        opportunity = Opportunity.objects.create(
            source_opportunity_id="crm-fallback-opportunity",
            name="商城快照名称",
            customer_name="商城快照客户",
            owner=owner,
            crm_raw_snapshot={"id": "crm-fallback-opportunity", "name": "快照名称"},
        )
        sync_opportunities.return_value = [opportunity.id]
        fetch_detail.side_effect = CrmSourceError("CRM 服务暂时不可用")

        response = opportunities(self.request(
            "get", f"/opportunities/{opportunity.id}", user_id=owner.auth_user_id, admin=False,
        ), opportunity.id)
        detail = self.response_json(response)["data"]["crm_detail"]

        self.assertEqual(detail["item"]["name"], "快照名称")
        self.assertEqual(detail["source"], "snapshot")

    @patch("maijie_mall_api.views_sales.fetch_crm_opportunity_detail")
    @patch("maijie_mall_api.views_sales.sync_crm_opportunities")
    def test_direct_owned_project_link_does_not_wait_for_crm_snapshot(self, sync_opportunities, fetch_detail):
        owner = current_user(self.request("get", "/auth/me", user_id="link-owner", admin=False))
        opportunity = Opportunity.objects.create(
            source_opportunity_id="crm-link-visible", name="本人负责项目",
            customer_name="客户", owner=owner,
        )
        sync_opportunities.return_value = (None, True)
        fetch_detail.return_value = {"item": {"id": "crm-link-visible"}, "integrators": [], "competitors": []}

        response = opportunities(self.request(
            "get", f"/opportunities/{opportunity.id}", user_id=owner.auth_user_id, admin=False,
        ), opportunity.id)

        self.assertEqual(response.status_code, 200, self.response_json(response))
        self.assertEqual(self.response_json(response)["data"]["id"], opportunity.id)
        sync_opportunities.assert_called_once()
        self.assertEqual(sync_opportunities.call_args.kwargs, {"background": True})

    @patch("maijie_mall_api.views_sales.fetch_crm_opportunity_detail")
    @patch("maijie_mall_api.views_sales.sync_crm_opportunities")
    def test_project_summary_does_not_load_live_crm_detail(self, sync_opportunities, fetch_detail):
        owner = current_user(self.request("get", "/auth/me", user_id="summary-owner", admin=False))
        opportunity = Opportunity.objects.create(
            source_opportunity_id="crm-summary", name="项目摘要", customer_name="客户", owner=owner,
        )
        sync_opportunities.return_value = [opportunity.id]

        response = opportunities(self.request(
            "get", f"/opportunities/{opportunity.id}", {"view": "summary"},
            user_id=owner.auth_user_id, admin=False,
        ), opportunity.id)

        self.assertEqual(response.status_code, 200, self.response_json(response))
        self.assertNotIn("crm_detail", self.response_json(response)["data"])
        fetch_detail.assert_not_called()

    @patch("maijie_mall_api.views_sales.sync_crm_opportunities")
    def test_direct_project_link_keeps_invisible_crm_projects_hidden(self, sync_opportunities):
        owner = current_user(self.request("get", "/auth/me", user_id="hidden-link-owner", admin=False))
        opportunity = Opportunity.objects.create(
            source_opportunity_id="crm-link-hidden", name="不可见项目", customer_name="客户", owner=owner,
        )
        sync_opportunities.return_value = (None, True)

        response = opportunities(self.request(
            "get", f"/opportunities/{opportunity.id}", user_id="hidden-link-viewer", admin=False,
        ), opportunity.id)

        self.assertEqual(response.status_code, 404)
        sync_opportunities.assert_called_once()
        self.assertEqual(sync_opportunities.call_args.kwargs, {"background": True})

    @patch("maijie_mall_api.views_sales.sync_crm_opportunities")
    def test_system_admin_project_detail_does_not_wait_for_crm_snapshot(self, sync_opportunities):
        opportunity = Opportunity.objects.create(
            source_opportunity_id="crm-admin-link", name="管理员查看项目", customer_name="客户",
        )
        sync_opportunities.return_value = (None, True)

        response = opportunities(self.request(
            "get", f"/opportunities/{opportunity.id}", {"view": "summary"},
            user_id="system-admin", admin=True,
        ), opportunity.id)

        self.assertEqual(response.status_code, 200, self.response_json(response))
        sync_opportunities.assert_called_once()
        self.assertEqual(sync_opportunities.call_args.kwargs, {"background": True})

    @patch("maijie_mall_api.views_sales.sync_crm_opportunities")
    def test_local_project_participant_remains_visible_with_crm_snapshot(self, sync_opportunities):
        owner = current_user(self.request("get", "/auth/me", user_id="local-owner", admin=False))
        viewer = current_user(self.request("get", "/auth/me", user_id="local-participant", admin=False))
        opportunity = Opportunity.objects.create(
            name="参与的商城项目", customer_name="客户", owner=owner,
            participants=[viewer.auth_user_id], created_by=owner,
        )
        sync_opportunities.return_value = []

        response = opportunities(self.request(
            "get", f"/opportunities/{opportunity.id}", user_id=viewer.auth_user_id, admin=False,
        ), opportunity.id)

        self.assertEqual(response.status_code, 200, self.response_json(response))

    @patch("maijie_mall_api.views_sales.sync_crm_opportunities")
    def test_solution_link_uses_local_scope_during_background_refresh(self, sync_opportunities):
        owner = current_user(self.request("get", "/auth/me", user_id="solution-link-owner", admin=False))
        opportunity = Opportunity.objects.create(
            source_opportunity_id="crm-solution-link", name="其他负责人项目", customer_name="客户", owner=owner,
        )
        solution = Solution.objects.create(
            opportunity=opportunity, name="已通过方案", created_by=owner,
            review_status="approved", version_no=1,
        )
        sync_opportunities.return_value = (None, True)

        response = solutions(self.request(
            "get", f"/solutions/{solution.id}", user_id=owner.auth_user_id, admin=False,
        ), solution.id)
        hidden = solutions(self.request(
            "get", f"/solutions/{solution.id}", user_id="solution-link-viewer", admin=False,
        ), solution.id)

        self.assertEqual(response.status_code, 200, self.response_json(response))
        self.assertEqual(self.response_json(response)["data"]["id"], solution.id)
        self.assertEqual(hidden.status_code, 404)
        self.assertEqual(sync_opportunities.call_count, 2)
        self.assertTrue(all(call.kwargs == {"background": True} for call in sync_opportunities.call_args_list))

    @patch("maijie_mall_api.views_sales.sync_crm_opportunities")
    def test_project_scope_splits_mine_from_all_crm_visible_opportunities(self, sync_opportunities):
        current = current_user(self.request("get", "/auth/me", user_id="scope-current", admin=False))
        other = current_user(self.request("get", "/auth/me", user_id="scope-other", admin=False))
        mine = Opportunity.objects.create(
            source_opportunity_id="scope-mine", name="我的项目", customer_name="客户甲", owner=current,
        )
        visible_other = Opportunity.objects.create(
            source_opportunity_id="scope-visible-other", name="可见项目", customer_name="客户乙", owner=other,
        )
        unresolved = Opportunity.objects.create(
            source_opportunity_id="scope-owner-missing", name="负责人待核实项目", customer_name="客户丁",
            owner=None, crm_owner_name="CRM 原负责人",
            crm_raw_snapshot={"owner": "CRM 原负责人", "ownerUserId": ""},
        )
        hidden = Opportunity.objects.create(
            source_opportunity_id="scope-hidden", name="CRM 不可见项目", customer_name="客户丙", owner=other,
        )
        sync_opportunities.return_value = [mine.id, visible_other.id, unresolved.id]

        mine_response = opportunities(self.request(
            "get", "/opportunities", {"scope": "mine"}, user_id="scope-current", admin=False,
        ))
        all_response = opportunities(self.request(
            "get", "/opportunities", {"scope": "all"}, user_id="scope-current", admin=False,
        ))

        mine_items = self.response_json(mine_response)["data"]["items"]
        all_items = self.response_json(all_response)["data"]["items"]
        self.assertEqual([item["id"] for item in mine_items], [mine.id])
        self.assertEqual({item["id"] for item in all_items}, {mine.id, visible_other.id, unresolved.id})
        self.assertEqual(next(item["owner_name"] for item in all_items if item["id"] == unresolved.id), "CRM 原负责人")
        self.assertNotIn(hidden.id, {item["id"] for item in all_items})

    @patch("maijie_mall_api.views_sales.sync_crm_opportunities")
    def test_system_admin_can_list_unassigned_local_project_outside_crm_scope(self, sync_opportunities):
        unassigned = Opportunity.objects.create(
            name="未分配导入项目",
            customer_name="导入客户",
            owner=None,
            created_by=None,
            opportunity_source="经营统计表（2026）",
        )
        Solution.objects.create(
            opportunity=unassigned,
            name="未分配导入项目方案",
            review_status="approved",
            is_current=True,
            version_no=1,
        )
        sync_opportunities.return_value = []

        admin_response = opportunities(self.request(
            "get", "/opportunities", {"scope": "all", "view": "summary"},
            user_id="scope-system-admin", admin=True,
        ))
        regular_response = opportunities(self.request(
            "get", "/opportunities", {"scope": "all", "view": "summary"},
            user_id="scope-regular-user", admin=False,
        ))

        admin_items = self.response_json(admin_response)["data"]["items"]
        regular_items = self.response_json(regular_response)["data"]["items"]
        admin_item = next(item for item in admin_items if item["id"] == unassigned.id)
        self.assertEqual(admin_item["owner_name"], "未分配")
        self.assertEqual(admin_item["solution_count"], 1)
        self.assertNotIn(unassigned.id, {item["id"] for item in regular_items})

    def test_project_creator_can_delete_local_opportunity(self):
        creator = current_user(self.request("get", "/auth/me", user_id="project-delete-creator", admin=False))
        opportunity = Opportunity.objects.create(
            name="本人创建项目",
            customer_name="测试客户",
            owner=creator,
            created_by=creator,
        )

        response = opportunities(
            self.request("delete", f"/opportunities/{opportunity.id}", user_id=creator.auth_user_id, admin=False),
            opportunity_id=opportunity.id,
        )

        self.assertEqual(response.status_code, 200, self.response_json(response))
        opportunity.refresh_from_db()
        self.assertTrue(opportunity.is_deleted)

    def test_project_creator_cannot_delete_crm_or_other_users_opportunity(self):
        creator = current_user(self.request("get", "/auth/me", user_id="project-delete-creator", admin=False))
        other = current_user(self.request("get", "/auth/me", user_id="project-delete-other", admin=False))
        admin = current_user(self.request("get", "/auth/me", user_id="project-delete-admin", admin=True))
        other_local = Opportunity.objects.create(
            name="他人创建项目",
            customer_name="测试客户",
            owner=creator,
            created_by=other,
        )
        crm_opportunity = Opportunity.objects.create(
            source_opportunity_id="project-delete-crm",
            name="CRM 项目",
            customer_name="测试客户",
            owner=creator,
            created_by=creator,
        )

        for opportunity in (other_local, crm_opportunity):
            with self.subTest(opportunity=opportunity.name):
                response = opportunities(
                    self.request("delete", f"/opportunities/{opportunity.id}", user_id=creator.auth_user_id, admin=False),
                    opportunity_id=opportunity.id,
                )
                self.assertEqual(response.status_code, 403, self.response_json(response))
                opportunity.refresh_from_db()
                self.assertFalse(opportunity.is_deleted)

        for opportunity in (other_local, crm_opportunity):
            with self.subTest(admin_opportunity=opportunity.name):
                response = opportunities(
                    self.request("delete", f"/opportunities/{opportunity.id}", user_id=admin.auth_user_id, admin=True),
                    opportunity_id=opportunity.id,
                )
                self.assertEqual(response.status_code, 403, self.response_json(response))
                opportunity.refresh_from_db()
                self.assertFalse(opportunity.is_deleted)

    @patch("maijie_mall_api.views_sales.sync_crm_opportunities")
    def test_project_summary_view_returns_only_board_fields(self, sync_opportunities):
        owner = current_user(self.request("get", "/auth/me", user_id="summary-owner"))
        opportunity = Opportunity.objects.create(
            source_opportunity_id="summary-opportunity",
            name="摘要项目",
            customer_name="摘要客户",
            owner=owner,
            project_overview="不应进入项目列表的大段资料",
        )
        sync_opportunities.return_value = [opportunity.id]

        response = opportunities(self.request(
            "get", "/opportunities", {"view": "summary", "page_size": 1000},
            user_id="summary-owner", admin=False,
        ))
        item = self.response_json(response)["data"]["items"][0]

        self.assertEqual(item["name"], "摘要项目")
        self.assertEqual(item["owner_name"], "用户summary-owner")
        self.assertIn("solution_count", item)
        self.assertEqual(item["source_opportunity_id"], "summary-opportunity")
        self.assertNotIn("project_overview", item)

    @patch("maijie_mall_api.views_sales.sync_crm_opportunities")
    def test_project_solution_count_requires_an_approved_version(self, sync_opportunities):
        owner = current_user(self.request("get", "/auth/me", user_id="solution-state-owner"))
        draft_opportunity = Opportunity.objects.create(
            source_opportunity_id="draft-solution-opportunity",
            name="只有草稿方案",
            customer_name="客户甲",
            owner=owner,
        )
        approved_opportunity = Opportunity.objects.create(
            source_opportunity_id="approved-solution-opportunity",
            name="已有通过方案",
            customer_name="客户乙",
            owner=owner,
        )
        Solution.objects.create(
            opportunity=draft_opportunity,
            name="草稿方案",
            created_by=owner,
            review_status="draft",
        )
        approved_solution = Solution.objects.create(
            opportunity=approved_opportunity,
            name="通过方案",
            created_by=owner,
            review_status="approved",
        )
        sync_opportunities.return_value = [draft_opportunity.id, approved_opportunity.id]

        response = opportunities(self.request(
            "get", "/opportunities", {"view": "summary", "page_size": 1000},
            user_id="solution-state-owner", admin=False,
        ))
        items = {item["id"]: item for item in self.response_json(response)["data"]["items"]}

        self.assertEqual(items[draft_opportunity.id]["solution_count"], 0)
        self.assertEqual(items[approved_opportunity.id]["solution_count"], 1)
        self.assertIsNone(items[draft_opportunity.id]["solution_id"])
        self.assertEqual(items[approved_opportunity.id]["solution_id"], approved_solution.id)

    @patch("maijie_mall_api.views_sales.sync_crm_opportunities")
    def test_project_summary_exposes_personal_working_draft_only_to_its_owner(self, sync_opportunities):
        owner = current_user(self.request("get", "/auth/me", user_id="personal-draft-owner", admin=False))
        other = current_user(self.request("get", "/auth/me", user_id="personal-draft-other", admin=True))
        opportunity = Opportunity.objects.create(
            source_opportunity_id="personal-draft-opportunity",
            name="个人草稿项目",
            customer_name="草稿客户",
            owner=owner,
        )
        workspace = Solution.objects.create(
            opportunity=opportunity,
            name="尚未保存为版本的方案",
            created_by=owner,
            version_no=0,
            review_status="draft",
        )
        SolutionWorkingDraft.objects.create(
            solution=workspace,
            user=owner,
            updated_by=owner,
            payload={"items": [{"snapshot_json": {"name": "草稿产品"}, "quantity": 1}]},
        )
        sync_opportunities.return_value = [opportunity.id]

        owner_response = opportunities(self.request(
            "get", "/opportunities", {"view": "summary", "page_size": 1000},
            user_id=owner.auth_user_id, admin=False,
        ))
        other_response = opportunities(self.request(
            "get", "/opportunities", {"view": "summary", "page_size": 1000},
            user_id=other.auth_user_id, admin=True,
        ))
        owner_item = self.response_json(owner_response)["data"]["items"][0]
        other_item = self.response_json(other_response)["data"]["items"][0]

        self.assertEqual(owner_item["solution_count"], 0)
        self.assertIsNone(owner_item["solution_id"])
        self.assertEqual(owner_item["personal_draft_solution_id"], workspace.id)
        self.assertEqual(other_item["solution_count"], 0)
        self.assertIsNone(other_item["solution_id"])
        self.assertIsNone(other_item["personal_draft_solution_id"])

    @patch("maijie_mall_api.views_sales.sync_crm_opportunities")
    def test_project_summary_ignores_personal_working_draft_amount(self, sync_opportunities):
        owner = current_user(self.request("get", "/auth/me", user_id="draft-amount-owner", admin=False))
        other = current_user(self.request("get", "/auth/me", user_id="draft-amount-other", admin=False))
        opportunity = Opportunity.objects.create(
            source_opportunity_id="draft-amount-opportunity",
            name="草稿金额项目",
            customer_name="草稿金额客户",
            owner=owner,
            order_type="集成业务",
            solution_amount=Decimal("100.00"),
        )
        solution = Solution.objects.create(
            opportunity=opportunity,
            name="当前方案",
            created_by=owner,
            review_status="approved",
            is_current=True,
            version_no=1,
        )
        SolutionWorkingDraft.objects.create(
            solution=solution,
            user=owner,
            updated_by=owner,
            payload={
                "items": [{
                    "quantity": 2,
                    "classroom_type": "标准教室",
                    "actual_factory_unit_price": 75,
                }],
                "roomCounts": {"标准教室": 3},
            },
        )
        sync_opportunities.return_value = [opportunity.id]

        owner_response = opportunities(self.request(
            "get", "/opportunities", {"view": "summary", "page_size": 1000},
            user_id=owner.auth_user_id, admin=False,
        ))
        other_response = opportunities(self.request(
            "get", "/opportunities", {"view": "summary", "page_size": 1000},
            user_id=other.auth_user_id, admin=False,
        ))

        owner_item = self.response_json(owner_response)["data"]["items"][0]
        other_item = self.response_json(other_response)["data"]["items"][0]
        self.assertEqual(owner_item["solution_amount"], 100.0)
        self.assertEqual(other_item["solution_amount"], 100.0)

    def test_recalculating_unapproved_draft_does_not_replace_project_amount(self):
        owner = current_user(self.request("get", "/auth/me", user_id="unapproved-amount-owner"))
        opportunity = Opportunity.objects.create(
            name="未生效草稿项目",
            customer_name="未生效草稿客户",
            owner=owner,
            solution_amount=Decimal("880.00"),
        )
        solution = Solution.objects.create(
            opportunity=opportunity,
            name="未生效草稿",
            created_by=owner,
            review_status="draft",
        )

        response = solution_items(self.request("post", "/solution-items", {
            "solution_id": solution.id,
            "quantity": 3,
            "actual_factory_unit_price": "120",
        }, user_id=owner.auth_user_id))

        self.assertEqual(response.status_code, 201, self.response_json(response))
        opportunity.refresh_from_db()
        self.assertEqual(opportunity.solution_amount, Decimal("880.00"))

    @patch("maijie_mall_api.views_sales.sync_crm_opportunities")
    def test_unapproved_solution_does_not_block_create(self, sync_opportunities):
        owner = current_user(self.request("get", "/auth/me", user_id="solution-create-owner"))
        opportunity = Opportunity.objects.create(
            source_opportunity_id="opp-unapproved-create",
            name="未审核方案商机",
            customer_name="测试客户",
            owner=owner,
        )
        sync_opportunities.return_value = [opportunity.id]
        first = solutions(self.request("post", "/solutions", {
            "opportunity_id": opportunity.id,
            "name": "待审核方案",
        }))
        self.assertEqual(first.status_code, 201)
        second = solutions(self.request("post", "/solutions", {
            "opportunity_id": opportunity.id,
            "name": "重新创建方案",
        }))
        self.assertEqual(second.status_code, 201)
        self.assertEqual(
            self.response_json(second)["data"]["id"],
            self.response_json(first)["data"]["id"],
        )
        self.assertEqual(
            Solution.objects.filter(opportunity=opportunity, version_no=0, is_deleted=False).count(),
            1,
        )

    def test_unpublished_workspace_is_visible_only_to_owner_until_first_saved_version(self):
        owner = current_user(self.request("get", "/solutions", user_id="workspace-owner"))
        other = current_user(self.request("get", "/solutions", user_id="workspace-other", admin=True))
        opportunity = Opportunity.objects.create(
            name="未发布方案商机",
            customer_name="测试客户",
            owner=owner,
        )
        workspace = Solution.objects.create(
            opportunity=opportunity,
            name="未发布工作区",
            created_by=owner,
            version_no=0,
            review_status="draft",
        )
        draft_payload = {
            "name": "退出后继续编辑的方案",
            "items": [{"snapshot_json": {"name": "自动保存产品"}, "quantity": 2}],
        }
        draft_saved = solution_working_draft(
            self.request(
                "put",
                f"/solutions/{workspace.id}/working-draft",
                draft_payload,
                user_id=owner.auth_user_id,
            ),
            solution_id=workspace.id,
        )
        draft_read = solution_working_draft(
            self.request(
                "get",
                f"/solutions/{workspace.id}/working-draft",
                user_id=owner.auth_user_id,
            ),
            solution_id=workspace.id,
        )

        visible = solutions(self.request("get", "/solutions", user_id="workspace-owner"))
        other_visible = solutions(self.request("get", "/solutions", user_id=other.auth_user_id, admin=True))
        direct = solutions(
            self.request("get", f"/solutions/{workspace.id}", user_id="workspace-owner"),
            solution_id=workspace.id,
        )
        self.assertEqual(
            [row["id"] for row in self.response_json(visible)["data"]],
            [workspace.id],
        )
        self.assertEqual(self.response_json(other_visible)["data"], [])
        self.assertEqual(direct.status_code, 200)
        self.assertEqual(draft_saved.status_code, 200)
        self.assertEqual(draft_read.status_code, 200)
        self.assertEqual(without_admin_prices(self.response_json(draft_read)["data"]["payload"]), {
            **draft_payload,
            "items": [{**draft_payload["items"][0], "a1_unit_price": None, "cost_price": None}],
            "roomWordAttachments": {},
        })

        other_direct = solutions(
            self.request("get", f"/solutions/{workspace.id}", user_id=other.auth_user_id, admin=True),
            solution_id=workspace.id,
        )
        self.assertEqual(other_direct.status_code, 404)

        saved = Solution.objects.create(
            opportunity=opportunity,
            repository_id=workspace.repository_id,
            base_version=workspace,
            name="已保存方案",
            created_by=owner,
            version_no=1,
            review_status="approved",
            is_current=True,
        )
        visible = solutions(self.request("get", "/solutions", user_id="workspace-owner"))
        self.assertEqual(
            [row["id"] for row in self.response_json(visible)["data"]],
            [saved.id],
        )

    @patch("maijie_mall_api.views_sales.sync_crm_opportunities", side_effect=CrmSourceError("CRM 暂不可用"))
    def test_create_solution_does_not_require_live_crm_sync(self, _sync_opportunities):
        owner = current_user(self.request("get", "/auth/me", user_id="crm-outage-owner"))
        owner.roles.add(Role.objects.get(code="salesperson"))
        opportunity = Opportunity.objects.create(
            source_opportunity_id="opp-crm-outage-create",
            name="CRM 暂不可用商机",
            customer_name="测试客户",
            owner=owner,
        )
        request = self.request("post", "/solutions", {
            "opportunity_id": opportunity.id,
            "name": "CRM 中断时创建方案",
        }, user_id="crm-outage-owner", admin=False)
        response = solutions(request)
        self.assertEqual(response.status_code, 201)

    def test_crm_can_read_approved_solution_products_and_project_url(self):
        owner = current_user(self.request("get", "/auth/me", user_id="crm-solution-reader"))
        opportunity = Opportunity.objects.create(
            source_opportunity_id="crm-opp-solution-products",
            name="CRM 方案项目",
            customer_name="CRM 客户",
            owner=owner,
        )
        product = Product.objects.create(
            name="方案产品 A",
            sku="CRM-SOLUTION-A",
            category=self.category,
            unit="台",
        )
        solution = Solution.objects.create(
            opportunity=opportunity,
            name="CRM 方案",
            created_by=owner,
            review_status="approved",
            is_current=True,
            version_no=0,
        )
        SolutionItem.objects.create(
            solution=solution,
            product=product,
            snapshot_json={"name": product.name, "sku": product.sku},
            quantity=2,
            classroom_type="标准教室",
        )

        response = crm_solution_products(
            self.request("get", f"/integrations/crm/opportunities/{opportunity.source_opportunity_id}/solution-products", admin=True),
            source_opportunity_id=opportunity.source_opportunity_id,
        )
        payload = self.response_json(response)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["data"]["solution"]["id"], solution.id)
        self.assertEqual(payload["data"]["products"][0]["quantity"], 2)
        self.assertEqual(payload["data"]["opportunity"]["project_detail_url"], payload["data"]["project_detail_url"])
        self.assertEqual(
            payload["data"]["project_detail_url"],
            f"https://oa.hzmaijie.com:4433/maijie-mall/#/opportunity/{opportunity.id}/solution/{solution.id}",
        )

    def test_crm_sourced_opportunity_cannot_be_edited_in_mall(self):
        owner = current_user(self.request("get", "/auth/me", user_id="crm-owner"))
        opportunity = Opportunity.objects.create(
            source_opportunity_id="opp-readonly",
            name="CRM 原名称",
            customer_name="CRM 客户",
            owner=owner,
        )

        response = opportunities(
            self.request("put", f"/opportunities/{opportunity.id}", {"name": "商城修改"}),
            opportunity_id=opportunity.id,
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.response_json(response)["code"], "CRM_SOURCE_READ_ONLY")
        opportunity.refresh_from_db()
        self.assertEqual(opportunity.name, "CRM 原名称")

    @patch("maijie_mall_api.views_sales.sync_crm_opportunities")
    def test_solution_versions_freeze_the_current_opportunity_snapshot(self, sync_opportunities):
        owner = current_user(self.request("get", "/auth/me", user_id="snapshot-owner"))
        opportunity = Opportunity.objects.create(
            source_opportunity_id="opp-snapshot",
            name="原始商机",
            customer_name="原始客户",
            owner=owner,
            crm_raw_snapshot={"id": "opp-snapshot", "name": "原始商机"},
        )
        sync_opportunities.return_value = [opportunity.id]
        created = solutions(self.request("post", "/solutions", {
            "opportunity_id": opportunity.id,
            "name": "协作方案",
        }))
        base = Solution.objects.get(id=self.response_json(created)["data"]["id"])
        self.assertEqual(base.opportunity_snapshot["name"], "原始商机")
        self.assertEqual(base.opportunity_snapshot["crm_raw_snapshot"]["name"], "原始商机")

        opportunity.name = "同步后的商机"
        opportunity.crm_raw_snapshot = {"id": "opp-snapshot", "name": "同步后的商机"}
        opportunity.save(update_fields=["name", "crm_raw_snapshot", "updated_at"])
        saved = solutions(self.request("post", f"/solutions/{base.id}/versions", {
            "name": "协作方案",
            "change_description": "同步商机资料后保存",
            "classroom_configs": {},
            "items": [],
        }), solution_id=base.id, action="versions")
        version = Solution.objects.get(id=self.response_json(saved)["data"]["id"])

        base.refresh_from_db()
        self.assertEqual(base.opportunity_snapshot["name"], "原始商机")
        self.assertEqual(version.opportunity_snapshot["name"], "同步后的商机")

    def test_formal_products_are_read_only_in_mall(self):
        product = Product.objects.create(
            product_archive_id=9001,
            name="只读正式商品",
            category=self.category,
            status="active",
        )
        requests = (
            ("post", "/products", None),
            ("put", f"/products/{product.id}", product.id),
            ("put", f"/products/{product.id}/status", product.id),
            ("delete", f"/products/{product.id}", product.id),
        )
        for request_method, path, product_id in requests:
            with self.subTest(method=request_method, path=path):
                response = products(
                    self.request(request_method, path, {"name": "越权修改", "status": "inactive"}),
                    product_id=product_id,
                    action="status" if path.endswith("/status") else None,
                )
                self.assertEqual(response.status_code, 405)
                self.assertEqual(self.response_json(response)["code"], "PRODUCT_READ_ONLY")

        product.refresh_from_db()
        self.assertEqual(product.name, "只读正式商品")
        self.assertEqual(product.status, "active")

    def test_local_converted_product_can_be_published_from_mall(self):
        product = Product.objects.create(name="待上架转正商品", category=self.category, status="draft")

        response = products(
            self.request("put", f"/products/{product.id}/status", {"status": "active"}),
            product_id=product.id,
            action="status",
        )

        self.assertEqual(response.status_code, 200)
        product.refresh_from_db()
        self.assertEqual(product.status, "active")
        self.assertEqual(self.response_json(response)["data"]["status"], "active")

    def test_discount_product_can_be_created_and_updated_locally(self):
        root = Category.objects.create(name="自制设备", parent=None, status="active")
        second = Category.objects.create(name="显示系统", parent=root, status="active")
        leaf = Category.objects.create(name="大屏", parent=second, status="active")
        created = discount_products(self.request("post", "/discount-products", {
            "name": "折扣大屏",
            "full_name": "折扣大屏产品",
            "target_category_id": leaf.id,
            "guide_price": "900",
            "cost_price": "600",
            "image_url": json.dumps(["/media/products/discount.png"]),
        }))
        self.assertEqual(created.status_code, 201)
        product_id = self.response_json(created)["data"]["id"]
        product = Product.objects.get(pk=product_id)
        self.assertTrue(product.is_discount)
        self.assertIsNone(product.product_archive_id)
        self.assertEqual(self.response_json(created)["data"]["category_path"], ["自制设备", "显示系统", "大屏"])

        updated = discount_products(
            self.request("put", f"/discount-products/{product_id}", {"name": "折扣大屏2", "status": "inactive"}),
            product_id=product_id,
        )
        self.assertEqual(updated.status_code, 200)
        product.refresh_from_db()
        self.assertEqual(product.name, "折扣大屏2")
        self.assertEqual(product.status, "inactive")

    @patch("maijie_mall_api.views_catalog.sync_product_catalog")
    def test_custom_products_are_managed_and_listed_separately(self, sync_catalog):
        created = custom_products(self.request("post", "/custom-products", {
            "name": "定制中控台",
            "full_name": "定制中控台产品",
            "guide_price": "1900",
            "cost_price": "1200",
            "image_url": json.dumps(["/media/products/custom.png"]),
        }))
        self.assertEqual(created.status_code, 201)
        product_id = self.response_json(created)["data"]["id"]
        product = Product.objects.get(pk=product_id)
        self.assertTrue(product.is_custom_product)
        self.assertFalse(product.is_discount)
        self.assertIsNone(product.product_archive_id)
        self.assertEqual(self.response_json(created)["data"]["category_path"], [])

        updated = custom_products(
            self.request("put", f"/custom-products/{product_id}", {
                "name": "定制中控台二代",
                "status": "active",
            }),
            product_id=product_id,
        )
        self.assertEqual(updated.status_code, 200)

        discount = Product.objects.create(
            name="折扣对照商品",
            category=self.category,
            status="active",
            is_discount=True,
        )
        ordinary = Product.objects.create(
            name="普通对照商品",
            category=self.category,
            status="active",
        )
        custom_listing = products(self.request("get", "/products", {
            "custom": "true",
            "mall_visible": "true",
            "status": "active",
            "view": "summary",
            "page_size": 100,
        }, user_id="custom-product-viewer", admin=False))
        custom_rows = self.response_json(custom_listing)["data"]["items"]
        self.assertEqual([row["id"] for row in custom_rows], [product_id])
        self.assertTrue(custom_rows[0]["is_custom_product"])

        ordinary_listing = products(self.request("get", "/products", {
            "local_only": "true",
            "page_size": 100,
        }))
        ordinary_ids = [row["id"] for row in self.response_json(ordinary_listing)["data"]["items"]]
        self.assertIn(ordinary.id, ordinary_ids)
        self.assertNotIn(product_id, ordinary_ids)
        self.assertNotIn(discount.id, ordinary_ids)
        sync_catalog.assert_not_called()

    def test_retired_archive_product_can_be_copied_to_custom_products(self):
        source = Product.objects.create(
            product_archive_id=99102,
            kingdee_code="ARCHIVE-99102",
            name="淘汰定制终端",
            full_name="淘汰定制终端产品",
            category=self.category,
            status="inactive",
            sku="ARCHIVE-SKU-99102",
            guide_price="2800",
        )

        imported = custom_products(self.request("post", "/custom-products", {
            "product_archive_id": source.product_archive_id,
        }))

        self.assertEqual(imported.status_code, 201)
        copy = Product.objects.get(pk=self.response_json(imported)["data"]["id"])
        self.assertTrue(copy.is_custom_product)
        self.assertFalse(copy.is_discount)
        self.assertIsNone(copy.product_archive_id)
        self.assertEqual(copy.custom_origin_product_id, source.id)
        self.assertTrue(copy.sku.startswith("CUSTOM-"))
        self.assertNotEqual(copy.sku, source.sku)
        self.assertEqual(copy.guide_price, Decimal("2800.00"))

    def test_retired_archive_product_is_copied_without_sync_link(self):
        source = Product.objects.create(
            product_archive_id=99101,
            kingdee_code="ARCHIVE-99101",
            name="淘汰讲台",
            full_name="淘汰讲台产品",
            category=self.category,
            status="inactive",
            sku="ARCHIVE-SKU-99101",
            guide_price="1800",
            a1_price="900",
            salesperson_price="1100",
            dealer_price="1300",
            budget_price="1600",
            market_reference_price="1700",
        )
        ProductMedia.objects.create(product=source, type="image", url="/api/maijie-mall/product-archive-products/99101/image")
        imported = discount_products(self.request("post", "/discount-products", {"product_archive_id": source.product_archive_id}))
        self.assertEqual(imported.status_code, 201)
        copy = Product.objects.get(pk=self.response_json(imported)["data"]["id"])
        self.assertTrue(copy.is_discount)
        self.assertIsNone(copy.product_archive_id)
        self.assertEqual(copy.discount_origin_product_id, source.id)
        self.assertNotEqual(copy.sku, source.sku)
        self.assertEqual(copy.budget_price, Decimal("1600.00"))
        self.assertEqual(copy.market_reference_price, Decimal("1700.00"))

        storefront = products(self.request("get", "/products", {
            "status": "active",
            "mall_visible": "true",
            "discount": "true",
            "view": "summary",
            "page_size": 100,
        }, user_id="discount-price-user", admin=False))
        storefront_copy = next(
            item for item in self.response_json(storefront)["data"]["items"]
            if item["id"] == copy.id
        )
        self.assertEqual(storefront_copy["display_price"], 1700.0)
        self.assertEqual(storefront_copy["display_price_label"], "媒体价格")

        discount_products(self.request("put", f"/discount-products/{copy.id}", {"name": "本地折扣讲台"}), product_id=copy.id)
        source.refresh_from_db()
        self.assertEqual(source.name, "淘汰讲台")
        self.assertEqual(Product.objects.get(pk=copy.id).name, "本地折扣讲台")

    def test_product_search_matches_colloquial_chinese_noun_suffix(self):
        table = Product.objects.create(name="固定排桌", category=self.category, status="active")
        Product.objects.create(name="电子讲台", category=self.category, status="active")

        response = products(self.request("get", "/products", {
            "local_only": "true",
            "status": "active",
            "keyword": "桌子",
            "page_size": 100,
        }))

        rows = self.response_json(response)["data"]["items"]
        self.assertEqual([row["id"] for row in rows], [table.id])

    @patch("maijie_mall_api.views_catalog.sync_product_catalog")
    def test_converted_product_list_excludes_product_archive_rows(self, sync_catalog):
        local_product = Product.objects.create(name="商城转正商品", category=self.category, status="draft")
        synced_product = Product.objects.create(
            product_archive_id=9002,
            name="产品档案同步商品",
            category=self.category,
            status="active",
        )

        response = products(self.request("get", "/products", {"local_only": "true"}))
        data = self.response_json(response)["data"]

        self.assertEqual([item["id"] for item in data["items"]], [local_product.id])
        self.assertEqual(data["total"], 1)
        sync_catalog.assert_not_called()
        self.assertNotIn(synced_product.id, [item["id"] for item in data["items"]])

        categories_response = categories(self.request("get", "/categories", {"local_only": "true"}))
        self.assertEqual(categories_response.status_code, 200)
        sync_catalog.assert_not_called()

    @patch("maijie_mall_api.views_catalog.sync_product_catalog")
    def test_product_categories_drive_mall_filter_and_display_config(self, _sync):
        domain = Category.objects.create(
            name="自制设备", sort_order=10, source_sort_order=10,
            display_order=10, source_origin="product_archive",
        )
        parent = Category.objects.create(
            name="显示设备", parent=domain, sort_order=20, source_sort_order=20,
            display_order=20, source_origin="product_archive",
        )
        child = Category.objects.create(
            name="智慧黑板", parent=parent, sort_order=20, source_sort_order=20,
            display_order=20, source_origin="product_archive",
        )
        other = Category.objects.create(
            name="扩声设备", parent=parent, sort_order=30, source_sort_order=30,
            display_order=30, source_origin="product_archive",
        )
        featured_product = Product.objects.create(name="黑板", category=child, status="active")
        ProductMedia.objects.create(
            product=featured_product,
            type="image",
            url="/api/maijie-mall/product-archive-products/100/image",
        )
        Product.objects.create(name="音箱", category=other, status="active")
        Product.objects.create(name="无关商品", category=self.category, status="active")

        Product.objects.create(
            name="同商品款式一",
            category=other,
            status="active",
            commodity_info={"id": "commodity-one"},
        )
        Product.objects.create(
            name="同商品款式二",
            category=other,
            status="active",
            commodity_info={"id": "commodity-one"},
        )

        filtered = products(self.request("get", "/products", {"category_id": domain.id, "status": "active"}))
        self.assertEqual(self.response_json(filtered)["data"]["total"], 4)
        filtered_second_level = products(self.request("get", "/products", {"category_id": parent.id, "status": "active"}))
        self.assertEqual(self.response_json(filtered_second_level)["data"]["total"], 4)

        category_tree = self.response_json(categories(self.request("get", "/categories")))["data"]
        category_domain = next(item for item in category_tree if item["id"] == domain.id)
        category_parent = next(item for item in category_domain["children"] if item["id"] == parent.id)
        category_other = next(item for item in category_parent["children"] if item["id"] == other.id)
        self.assertEqual(category_domain["product_count"], 1)
        self.assertEqual(category_parent["product_count"], 1)
        self.assertEqual(category_other["product_count"], 1)

        updated = categories(
            self.request("put", f"/categories/{child.id}", {"status": "inactive"}),
            category_id=child.id,
        )
        child.refresh_from_db()
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(child.status, "inactive")
        self.assertEqual(child.sort_order, 20)

        visible = categories(self.request("get", "/categories"))
        visible_domain = next(
            item for item in self.response_json(visible)["data"] if item["id"] == domain.id
        )
        visible_parent = next(item for item in visible_domain["children"] if item["id"] == parent.id)
        visible_children = visible_parent["children"]
        self.assertEqual(
            visible_domain["image_url"],
            "/api/maijie-mall/product-archive-products/100/image?width=480&image_quality=detail-v2",
        )
        self.assertNotIn(child.id, [item["id"] for item in visible_children])

        complete = categories(self.request("get", "/categories", {"include_inactive": "true"}))
        complete_domain = next(
            item for item in self.response_json(complete)["data"] if item["id"] == domain.id
        )
        complete_parent = next(item for item in complete_domain["children"] if item["id"] == parent.id)
        complete_children = complete_parent["children"]
        self.assertIn(child.id, [item["id"] for item in complete_children])

        stale = Category.objects.create(
            name="历史旧分类",
            parent=parent,
            source_origin="product_archive",
            status="inactive",
            display_order=99,
        )
        complete_after_stale = categories(self.request("get", "/categories", {"include_inactive": "true"}))
        stale_domain = next(
            item for item in self.response_json(complete_after_stale)["data"] if item["id"] == domain.id
        )
        stale_parent = next(item for item in stale_domain["children"] if item["id"] == parent.id)
        self.assertNotIn(stale.id, [item["id"] for item in stale_parent["children"]])

        storefront = products(self.request("get", "/products", {"mall_visible": "true", "status": "active"}))
        storefront_names = [item["name"] for item in self.response_json(storefront)["data"]["items"]]
        self.assertNotIn("黑板", storefront_names)
        self.assertNotIn("音箱", storefront_names)
        self.assertIn("无关商品", storefront_names)

        searched = products(self.request("get", "/products", {
            "mall_visible": "true",
            "status": "active",
            "keyword": "音箱",
        }))
        self.assertEqual(self.response_json(searched)["data"]["items"], [])
        self.assertEqual(self.response_json(searched)["data"]["total"], 0)

        hidden_parent = categories(
            self.request("put", f"/categories/{parent.id}", {"status": "inactive"}),
            category_id=parent.id,
        )
        parent.refresh_from_db()
        child.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual(hidden_parent.status_code, 200)
        self.assertEqual(parent.status, "inactive")
        self.assertEqual(child.status, "inactive")
        self.assertEqual(other.status, "inactive")

        shown_parent = categories(
            self.request("put", f"/categories/{parent.id}", {"status": "active"}),
            category_id=parent.id,
        )
        parent.refresh_from_db()
        child.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual(shown_parent.status_code, 200)
        self.assertEqual(parent.status, "active")
        self.assertEqual(child.status, "active")
        self.assertEqual(other.status, "active")

    @patch("maijie_mall_api.views_catalog.sync_product_catalog")
    def test_storefront_keeps_inactive_products_bound_to_a_commodity(self, _sync):
        domain = Category.objects.create(
            name="自制设备", source_origin="product_archive", status="active", display_order=10,
        )
        second = Category.objects.create(
            name="教室板书系列产品", parent=domain,
            source_origin="product_archive", status="active", display_order=20,
        )
        third = Category.objects.create(
            name="单板形式板书产品", parent=second,
            source_origin="product_archive", status="active", display_order=30,
        )
        commodity = {
            "id": 108,
            "name": "互联书写白板",
            "shortName": "11111互联书写白板",
            "status": "启用",
        }
        first = Product.objects.create(
            product_archive_id=325, name="100寸常规绿板", category=third,
            status="inactive", commodity_info={**commodity, "sortOrder": 1},
        )
        second_member = Product.objects.create(
            product_archive_id=330, name="100寸常规白板", category=third,
            status="inactive", commodity_info={**commodity, "sortOrder": 0},
        )
        Product.objects.create(
            product_archive_id=331, name="未绑定淘汰产品", category=third, status="inactive",
        )

        response = products(self.request("get", "/products", {
            "status": "active",
            "mall_visible": "true",
            "commodity_only": "1",
            "category_id": domain.id,
            "page_size": 100,
        }))

        rows = self.response_json(response)["data"]["items"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["name"], "11111互联书写白板")
        self.assertEqual(rows[0]["status"], "active")
        self.assertEqual(
            [row["id"] for row in rows[0]["commodity_products"]],
            [second_member.id, first.id],
        )
        detail = products(
            self.request("get", f"/products/{second_member.id}"),
            product_id=second_member.id,
        )
        self.assertEqual(self.response_json(detail)["data"]["status"], "active")
        self.assertEqual(
            [row["id"] for row in self.response_json(detail)["data"]["commodity_products"]],
            [second_member.id, first.id],
        )
        category_tree = self.response_json(categories(self.request("get", "/categories")))["data"]
        category_domain = next(row for row in category_tree if row["id"] == domain.id)
        category_second = next(row for row in category_domain["children"] if row["id"] == second.id)
        category_third = next(row for row in category_second["children"] if row["id"] == third.id)
        self.assertEqual(category_third["product_count"], 1)

    @patch("maijie_mall_api.views_catalog.sync_product_catalog")
    def test_storefront_defaults_to_representative_without_reordering_members(self, _sync):
        domain = Category.objects.create(
            name="自制设备", source_origin="product_archive", status="active", display_order=10,
        )
        second = Category.objects.create(
            name="智能讲台系列产品", parent=domain,
            source_origin="product_archive", status="active", display_order=20,
        )
        third = Category.objects.create(
            name="讲台附件系列产品", parent=second,
            source_origin="product_archive", status="active", display_order=30,
        )
        commodity = {
            "id": 116,
            "name": "讲台配件附件模块",
            "shortName": "机柜托盘",
            "status": "启用",
            "representativeProductId": 765,
        }
        first_binding = Product.objects.create(
            product_archive_id=764,
            name="机柜二合一托盘",
            category=third,
            status="active",
            commodity_info={
                **commodity,
                "bindingSortOrder": 0,
                "sortOrder": 1,
                "isRepresentative": False,
            },
        )
        representative = Product.objects.create(
            product_archive_id=765,
            name="机柜三合一托盘",
            category=third,
            status="active",
            commodity_info={
                **commodity,
                "bindingSortOrder": 1,
                "sortOrder": 0,
                "isRepresentative": True,
            },
        )

        response = products(self.request("get", "/products", {
            "status": "active",
            "mall_visible": "true",
            "commodity_only": "1",
            "category_id": third.id,
            "page_size": 100,
        }))
        card = self.response_json(response)["data"]["items"][0]

        self.assertEqual(card["id"], representative.id)
        self.assertEqual(card["name"], "机柜托盘")
        self.assertEqual(
            [row["id"] for row in card["commodity_products"]],
            [first_binding.id, representative.id],
        )
        detail = products(
            self.request("get", f"/products/{representative.id}"),
            product_id=representative.id,
        )
        self.assertEqual(
            [row["id"] for row in self.response_json(detail)["data"]["commodity_products"]],
            [first_binding.id, representative.id],
        )

    @patch("maijie_mall_api.views_catalog.sync_product_catalog")
    def test_commodity_card_keeps_lowest_display_price_without_member_solution_override(self, _sync):
        domain = Category.objects.create(
            name="自制设备", source_origin="product_archive", status="active", display_order=10,
        )
        category = Category.objects.create(
            name="组合商品", parent=domain, source_origin="product_archive", status="active", display_order=20,
        )
        commodity = {
            "id": 117,
            "name": "组合商品",
            "shortName": "组合商品",
            "status": "启用",
            "representativeProductId": 770,
        }
        representative = Product.objects.create(
            product_archive_id=770,
            name="代表产品",
            category=category,
            status="active",
            guide_price="300.00",
            a1_price="100.00",
            salesperson_price="200.00",
            commodity_info={**commodity, "isRepresentative": True, "bindingSortOrder": 0},
        )
        lower_member = Product.objects.create(
            product_archive_id=771,
            name="低价产品",
            category=category,
            status="active",
            guide_price="180.00",
            a1_price="80.00",
            salesperson_price="120.00",
            commodity_info={**commodity, "isRepresentative": False, "bindingSortOrder": 1},
        )
        price_password = self.unlock_price_settings()
        preference = mall_price_preference(self.request("put", "/mall-price-preference", {
            "access_password": price_password,
            "price_type": "salesperson",
            "adjustments": {
                "market_reference": 0,
                "budget": 0,
                "dealer": 0,
                "salesperson": 10,
            },
        }))
        self.assertEqual(preference.status_code, 200)

        response = products(self.request("get", "/products", {
            "status": "active",
            "mall_visible": "true",
            "commodity_only": "1",
            "category_id": domain.id,
            "page_size": 100,
        }))

        card = self.response_json(response)["data"]["items"][0]
        self.assertEqual(card["id"], representative.id)
        self.assertEqual(card["display_price"], 132.0)
        self.assertIsNone(card["solution_price_override"])
        members = {row["id"]: row for row in card["commodity_products"]}
        self.assertEqual(
            members[representative.id]["solution_price_override"]["price"],
            220.0,
        )
        self.assertEqual(
            members[lower_member.id]["solution_price_override"]["price"],
            132.0,
        )

    @patch("maijie_mall_api.views_catalog.sync_product_catalog")
    def test_option_product_lookup_can_read_active_products_from_hidden_category(self, _sync):
        root = Category.objects.create(
            name="自制设备", source_origin="product_archive", status="active",
            display_order=10,
        )
        second = Category.objects.create(
            name="智能讲台系列产品", parent=root, source_origin="product_archive",
            status="active", display_order=20,
        )
        accessory_category = Category.objects.create(
            name="讲台附件系列产品", parent=second, source_origin="product_archive",
            status="inactive", mall_status_override="inactive", display_order=30,
        )
        accessory = Product.objects.create(
            name="电动双屏支架", category=accessory_category, status="active",
            guide_price="1200",
        )

        hidden = products(self.request("get", "/products", {
            "category_id": accessory_category.id,
            "mall_visible": "true",
            "include_unbound": "true",
            "status": "active",
            "page_size": 100,
        }))
        self.assertEqual(self.response_json(hidden)["data"]["total"], 0)

        options = products(self.request("get", "/products", {
            "category_id": accessory_category.id,
            "mall_visible": "true",
            "include_inactive_categories": "true",
            "include_unbound": "true",
            "status": "active",
            "page_size": 100,
        }))
        option_rows = self.response_json(options)["data"]["items"]
        self.assertEqual([row["id"] for row in option_rows], [accessory.id])

    @patch("maijie_mall_api.views_catalog.sync_product_catalog")
    def test_product_archive_id_lookup_resolves_synced_mall_product(self, sync_catalog):
        archive_product = Product.objects.create(
            product_archive_id=73001,
            name="档案选配产品",
            category=self.category,
            status="active",
            guide_price="1680",
            a1_price="900",
            salesperson_price="1200",
        )
        Product.objects.create(
            product_archive_id=73002,
            name="其他档案产品",
            category=self.category,
            status="active",
        )
        price_password = self.unlock_price_settings()
        preference = mall_price_preference(self.request("put", "/mall-price-preference", {
            "access_password": price_password,
            "price_type": "salesperson",
            "adjustments": {
                "market_reference": 0,
                "budget": 0,
                "dealer": 0,
                "salesperson": 10,
            },
        }))
        self.assertEqual(preference.status_code, 200)

        response = products(self.request("get", "/products", {
            "product_archive_id": archive_product.product_archive_id,
            "source_only": "1",
            "mall_price_context": "true",
            "view": "summary",
            "page_size": 10,
        }))

        data = self.response_json(response)["data"]
        self.assertEqual([row["id"] for row in data["items"]], [archive_product.id])
        self.assertEqual(data["items"][0]["guide_price"], 1680.0)
        self.assertEqual(data["items"][0]["display_price"], 1320.0)
        self.assertEqual(
            data["items"][0]["solution_price_override"]["field"],
            "actual_factory_unit_price",
        )
        sync_catalog.assert_not_called()

    def test_temp_product_editor_can_add_third_and_fourth_categories(self):
        root = Category.objects.create(name="临时一级")
        second_response = categories(
            self.request(
                "post",
                "/categories",
                {"name": "临时二级", "parent_id": root.id, "pending": True},
                user_id="category-editor",
                admin=False,
            ),
        )
        self.assertEqual(second_response.status_code, 422)
        second = Category.objects.create(
            name="临时二级",
            parent=root,
            source_origin="product_archive",
            status="active",
        )

        third_response = categories(
            self.request(
                "post",
                "/categories",
                {"name": "临时三级", "parent_id": second.id, "pending": True},
                user_id="category-editor",
                admin=False,
            ),
        )
        self.assertEqual(third_response.status_code, 201)
        third = Category.objects.get(id=self.response_json(third_response)["data"]["id"])
        self.assertEqual(third.parent_id, second.id)

        fourth_response = categories(self.request(
            "post", "/categories", {"name": "临时四级归属", "parent_id": third.id, "pending": True},
            user_id="category-editor", admin=False,
        ))
        self.assertEqual(fourth_response.status_code, 201)
        fourth = Category.objects.get(pk=self.response_json(fourth_response)["data"]["id"])
        self.assertEqual((fourth.parent_id, fourth.source_origin), (third.pk, "temp_pending"))
        too_deep_response = categories(
            self.request(
                "post",
                "/categories",
                {"name": "不允许的五级", "parent_id": fourth.id, "pending": True},
                user_id="category-editor",
                admin=False,
            ),
        )
        self.assertEqual(too_deep_response.status_code, 422)

    def test_category_creation_preserves_pure_numeric_names(self):
        parent = Category.objects.create(name="数字分类一级")
        root = Category.objects.create(name="数字分类二级", parent=parent)
        for name in ("1", "123"):
            with self.subTest(name=name):
                response = categories(
                    self.request(
                        "post",
                        "/categories",
                        {"name": name, "parent_id": root.id},
                        user_id="numeric-category-editor",
                        admin=True,
                    ),
                )
                self.assertEqual(response.status_code, 201)
                self.assertEqual(self.response_json(response)["data"]["name"], name)

    def test_categories_can_be_reordered_around_archive_categories(self):
        root = Category.objects.create(
            name="自制设备",
            source_origin="product_archive",
            sort_order=10,
            source_sort_order=10,
            display_order="10",
        )
        second = Category.objects.create(
            name="显示设备",
            parent=root,
            source_origin="product_archive",
            sort_order=10,
            source_sort_order=10,
            display_order="10",
        )
        archive_first = Category.objects.create(
            name="显示类产品",
            parent=second,
            source_origin="product_archive",
            sort_order=20,
            source_sort_order=20,
            display_order="20",
        )
        archive_second = Category.objects.create(
            name="音频类产品",
            parent=second,
            source_origin="product_archive",
            sort_order=30,
            source_sort_order=30,
            display_order="30",
        )

        created = categories(self.request(
            "post",
            "/categories",
            {"name": "商城推荐", "parent_id": second.id},
        ))
        self.assertEqual(created.status_code, 201)
        local_id = self.response_json(created)["data"]["id"]

        moved = categories(self.request(
            "put",
            f"/categories/{local_id}",
            {"before_id": archive_second.id},
        ), category_id=local_id)
        self.assertEqual(moved.status_code, 200)
        local = Category.objects.get(pk=local_id)
        self.assertEqual(str(local.display_order), "25.000000")

        archive_first.refresh_from_db()
        archive_second.refresh_from_db()
        self.assertEqual(str(archive_first.display_order), "20.000000")
        self.assertEqual(str(archive_second.display_order), "30.000000")

        complete = categories(self.request("get", "/categories", {"local_only": "true"}))
        data = self.response_json(complete)["data"]
        root_row = next(item for item in data if item["id"] == root.id)
        second_row = next(item for item in root_row["children"] if item["id"] == second.id)
        self.assertEqual(
            [item["id"] for item in second_row["children"]],
            [archive_first.id, local.id, archive_second.id],
        )

        moved_archive = categories(self.request(
            "put",
            f"/categories/{archive_second.id}",
            {"before_id": archive_first.id},
        ), category_id=archive_second.id)
        self.assertEqual(moved_archive.status_code, 403)
        self.assertEqual(self.response_json(moved_archive)["code"], "SOURCE_CATEGORY_ORDER_READ_ONLY")
        archive_first.refresh_from_db()
        archive_second.refresh_from_db()
        self.assertLess(archive_first.display_order, archive_second.display_order)

    def test_local_second_level_category_with_empty_local_child_can_be_deleted(self):
        root = Category.objects.create(
            name="合作设备",
            source_origin="product_archive",
            sort_order=10,
            source_sort_order=10,
            display_order=10,
        )
        second = Category.objects.create(
            name="旧商城二级分类",
            parent=root,
            source_origin="local",
            display_order=10,
        )
        third = Category.objects.create(
            name="旧商城三级分类",
            parent=second,
            source_origin="local",
            display_order=10,
        )

        response = categories(
            self.request("delete", f"/categories/{second.id}"),
            category_id=second.id,
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Category.objects.filter(id__in=[second.id, third.id]).exists())
        self.assertEqual(self.response_json(response)["data"]["deleted_category_count"], 2)

    @patch("maijie_mall_api.views_catalog.sync_product_catalog")
    def test_product_summary_view_skips_detail_payload(self, _sync):
        archive_updated_at = datetime(2026, 9, 11, 6, 0, tzinfo=dt_timezone.utc)
        product = Product.objects.create(
            name="摘要商品",
            category=self.category,
            status="active",
            product_archive_id=200,
            archive_updated_at=archive_updated_at,
            description="不应进入商品卡片列表的大段详情",
            customization_config={"颜色": ["黑色", "白色"]},
        )
        ProductMedia.objects.create(
            product=product,
            type="image",
            url="/api/maijie-mall/product-archive-products/200/image",
        )
        ProductMedia.objects.create(
            product=product,
            type="image",
            url="/api/maijie-mall/product-archive-products/200/image?slot=detail-1",
            sort_order=2,
        )

        response = products(self.request("get", "/products", {"view": "summary"}))
        item = self.response_json(response)["data"]["items"][0]

        self.assertEqual(item["name"], "摘要商品")
        revision = "2026-09-11T06%3A00%3A00%2B00%3A00"
        self.assertEqual(
            item["image_url"],
            f"/api/maijie-mall/product-archive-products/200/image?width=480&revision={revision}&image_quality=detail-v2",
        )
        self.assertEqual(item["image_urls"], [
            f"/api/maijie-mall/product-archive-products/200/image?width=480&revision={revision}&image_quality=detail-v2",
            f"/api/maijie-mall/product-archive-products/200/image?slot=detail-1&width=480&revision={revision}&image_quality=detail-v2",
        ])
        self.assertNotIn("description", item)
        self.assertNotIn("attributes", item)
        self.assertNotIn("customization_config", item)

    @patch("maijie_mall_api.views_catalog.sync_product_catalog")
    def test_storefront_can_request_forced_background_catalog_refresh(self, sync_catalog):
        sync_catalog.return_value = ({"skipped": True, "in_progress": True}, True)

        response = products(self.request("get", "/products", {
            "mall_visible": "true",
            "refresh_catalog": "1",
        }))

        sync_catalog.assert_called_once_with(force=True, background=True)
        self.assertTrue(self.response_json(response)["data"]["syncing"])

    @patch("maijie_mall_api.views_catalog.request_product_image")
    def test_source_product_thumbnail_is_webp_and_cached(self, request_product_image):
        image_bytes = io.BytesIO()
        Image.new("RGB", (1280, 720), (34, 85, 170)).save(image_bytes, format="PNG")
        body = image_bytes.getvalue()
        request_product_image.return_value = {
            "body": body,
            "content_type": "image/png",
            "content_length": str(len(body)),
            "cache_control": "private, max-age=300",
        }
        Product.objects.create(
            name="缩略图商品",
            category=self.category,
            status="active",
            product_archive_id=100,
            archive_updated_at=timezone.now(),
        )

        with tempfile.TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            first = product_archive_image(self.request("get", "/product-archive-products/100/image", {"width": 480, "revision": "revision-1"}), product_archive_id=100)
            second = product_archive_image(self.request("get", "/product-archive-products/100/image", {"width": 480, "revision": "revision-1"}), product_archive_id=100)
            revised = product_archive_image(self.request("get", "/product-archive-products/100/image", {"width": 480, "revision": "revision-2"}), product_archive_id=100)
            cache_files = list((Path(media_root) / "products" / "source-thumbnails").glob("*.webp"))
            self.assertEqual(len(cache_files), 2)
            self.assertTrue(all(path.is_file() for path in cache_files))
            cached_bytes = cache_files[0].read_bytes()

        self.assertEqual(request_product_image.call_count, 2)
        self.assertEqual(first["Content-Type"], "image/webp")
        self.assertEqual(first["Cache-Control"], "private, max-age=86400")
        self.assertEqual(second["Content-Type"], "image/webp")
        self.assertEqual(second.content, first.content)
        self.assertEqual(revised["Content-Type"], "image/webp")
        self.assertEqual(cached_bytes, first.content)
        with Image.open(io.BytesIO(first.content)) as thumbnail:
            self.assertEqual(thumbnail.format, "WEBP")

    def test_manual_task_can_be_edited_and_moved_between_workflow_states(self):
        opportunity = Opportunity.objects.create(
            name="任务流商机", customer_name="任务流客户", owner=AppUser.objects.create(
                auth_user_id="task-owner", name="任务负责人", can_use_system_admin=True,
            ),
        )
        created = tasks(self.request("post", "/tasks", {
            "title": "确认需求", "opportunity_id": opportunity.id, "priority": "normal",
        }))
        task_id = self.response_json(created)["data"]["id"]

        started = tasks(self.request("put", f"/tasks/{task_id}", {
            "status": "doing", "title": "确认最终需求", "priority": "high", "due_date": "2026-08-08",
        }), task_id=task_id)
        self.assertEqual(started.status_code, 200)
        item = Task.objects.get(id=task_id)
        self.assertEqual(item.status, "doing")
        self.assertEqual(item.title, "确认最终需求")
        self.assertEqual(item.priority, "high")

        tasks(self.request("put", f"/tasks/{task_id}", {"status": "done"}), task_id=task_id)
        tasks(self.request("put", f"/tasks/{task_id}", {"status": "pending"}), task_id=task_id)
        item.refresh_from_db()
        self.assertEqual(item.status, "pending")

        deleted = tasks(self.request("delete", f"/tasks/{task_id}"), task_id=task_id)
        self.assertEqual(deleted.status_code, 200)
        self.assertFalse(Task.objects.filter(id=task_id).exists())

    def test_presales_task_is_visible_in_my_tasks_and_status_stays_in_sync(self):
        owner = AppUser.objects.create(auth_user_id="presales-owner", name="售前负责人", can_use_system_admin=True)
        opportunity = Opportunity.objects.create(name="教室改造", customer_name="实验中学", owner=owner)

        created = opportunities(
            self.request("post", f"/opportunities/{opportunity.id}/presales-tasks", {
                "node_key": "requirement_confirm", "title": "确认教室数量",
            }),
            opportunity_id=opportunity.id,
            action="presales-tasks",
        )
        record_id = self.response_json(created)["data"]["id"]
        synced = Task.objects.get(task_type="presales_workflow", reference_id=record_id)
        self.assertEqual(synced.status, "pending")
        self.assertEqual(synced.workflow_node, "requirement_confirm")

        tasks(self.request("put", f"/tasks/{synced.id}", {"status": "doing"}), task_id=synced.id)
        self.assertEqual(PresalesRecord.objects.get(id=record_id).status, "doing")

        opportunities(
            self.request("post", f"/opportunities/{opportunity.id}/presales-tasks/{record_id}/complete", {
                "note": "数量已确认",
            }),
            opportunity_id=opportunity.id,
            action="presales-tasks",
            record_id=record_id,
            sub_action="complete",
        )
        synced.refresh_from_db()
        self.assertEqual(synced.status, "done")

    @patch("maijie_mall_api.views_sales.sync_crm_opportunities")
    def test_deleting_presales_task_removes_project_record_and_recalculates_progress(self, sync_opportunities):
        owner = AppUser.objects.create(auth_user_id="delete-owner", name="删除负责人", can_use_system_admin=True)
        opportunity = Opportunity.objects.create(
            name="删除同步商机", customer_name="同步客户", owner=owner, presales_completed=True,
        )
        sync_opportunities.return_value = [opportunity.id]
        created = opportunities(
            self.request("post", f"/opportunities/{opportunity.id}/presales-tasks", {
                "node_key": "requirement_confirm", "title": "待删除的节点任务",
            }),
            opportunity_id=opportunity.id,
            action="presales-tasks",
        )
        record_id = self.response_json(created)["data"]["id"]
        task = Task.objects.get(task_type="presales_workflow", reference_id=record_id)
        opportunity.presales_completed = True
        opportunity.save(update_fields=["presales_completed", "updated_at"])

        deleted = tasks(self.request("delete", f"/tasks/{task.id}"), task_id=task.id)

        self.assertEqual(deleted.status_code, 200)
        self.assertFalse(Task.objects.filter(id=task.id).exists())
        self.assertFalse(PresalesRecord.objects.filter(id=record_id).exists())
        opportunity.refresh_from_db()
        self.assertFalse(opportunity.presales_completed)

        progress = opportunities(
            self.request("get", f"/opportunities/{opportunity.id}/presales-progress"),
            opportunity_id=opportunity.id,
            action="presales-progress",
        )
        progress_data = self.response_json(progress)["data"]
        requirement_node = next(node for node in progress_data["nodes"] if node["key"] == "requirement_confirm")
        self.assertEqual(requirement_node["tasks"], [])
        self.assertEqual(requirement_node["counts"], {"pending": 0, "doing": 0, "done": 0})

    def test_conversion_request_creates_and_closes_product_approval_task(self):
        created = temp_products(self.request("post", "/temp-products", self.review_ready_temp_payload("待审核讲台")))
        temp_id = self.response_json(created)["data"]["id"]

        temp_products(
            self.request("post", f"/temp-products/{temp_id}/conversion-request", {"note": "申请入库"}),
            product_id=temp_id,
            action="conversion-request",
        )
        approval = Task.objects.get(task_type="temp_product_conversion", reference_id=temp_id)
        self.assertEqual(approval.status, "pending")

        forbidden = tasks(self.request("delete", f"/tasks/{approval.id}"), task_id=approval.id)
        self.assertEqual(forbidden.status_code, 409)
        self.assertTrue(Task.objects.filter(id=approval.id).exists())

        temp_products(
            self.request("post", f"/temp-products/{temp_id}/conversion-review/approve", {}),
            product_id=temp_id,
            action="conversion-approve",
        )
        approval.refresh_from_db()
        self.assertEqual(approval.status, "done")

    def test_pending_and_converted_temp_products_are_immutable(self):
        created = temp_products(self.request("post", "/temp-products", self.review_ready_temp_payload("待审核商品")))
        temp_id = self.response_json(created)["data"]["id"]
        temp_products(
            self.request("post", f"/temp-products/{temp_id}/conversion-request", {"note": "申请入库"}),
            product_id=temp_id,
            action="conversion-request",
        )

        updated = temp_products(
            self.request("put", f"/temp-products/{temp_id}", {"name": "审核中被修改"}),
            product_id=temp_id,
        )
        deleted = temp_products(
            self.request("delete", f"/temp-products/{temp_id}"),
            product_id=temp_id,
        )

        self.assertEqual(updated.status_code, 409)
        self.assertEqual(deleted.status_code, 409)
        self.assertEqual(TempProduct.objects.get(id=temp_id).name, "待审核商品")
        self.assertTrue(Task.objects.filter(task_type="temp_product_conversion", reference_id=temp_id).exists())

        item = TempProduct.objects.get(id=temp_id)
        item.conversion_status = "converted"
        item.converted = True
        item.save(update_fields=["conversion_status", "converted", "updated_at"])
        converted_update = temp_products(
            self.request("put", f"/temp-products/{temp_id}", {"name": "转正后被修改"}),
            product_id=temp_id,
        )
        converted_delete = temp_products(
            self.request("delete", f"/temp-products/{temp_id}"),
            product_id=temp_id,
        )
        self.assertEqual(converted_update.status_code, 409)
        self.assertEqual(converted_delete.status_code, 409)

    def test_temp_product_delete_cleans_conversion_task_and_legacy_conversion_is_disabled(self):
        user = current_user(self.request("get", "/auth/me"))
        item = TempProduct.objects.create(name="可删除商品", created_by=user)
        Task.objects.create(
            title="遗留审核任务",
            task_type="temp_product_conversion",
            reference_type="temp_product",
            reference_id=item.id,
            created_by=user,
        )
        existing_product = Product.objects.create(name="已有正式商品", category=self.category)

        legacy = temp_products(
            self.request("put", f"/temp-products/{item.id}/converted", {"product_id": existing_product.id}),
            product_id=item.id,
            action="converted",
        )
        self.assertEqual(legacy.status_code, 405)
        item.refresh_from_db()
        self.assertFalse(item.converted)

        deleted = temp_products(self.request("delete", f"/temp-products/{item.id}"), product_id=item.id)
        self.assertEqual(deleted.status_code, 200)
        self.assertFalse(TempProduct.objects.filter(id=item.id).exists())
        self.assertFalse(Task.objects.filter(task_type="temp_product_conversion", reference_id=item.id).exists())

    def test_temp_product_review_rechecks_status_after_locking(self):
        created = temp_products(self.request("post", "/temp-products", self.review_ready_temp_payload("并发审核商品")))
        temp_id = self.response_json(created)["data"]["id"]
        temp_products(
            self.request("post", f"/temp-products/{temp_id}/conversion-request", {}),
            product_id=temp_id,
            action="conversion-request",
        )
        locked_item = TempProduct.objects.get(id=temp_id)
        locked_item.conversion_status = "rejected"

        with patch("maijie_mall_api.views_workflow.TempProduct.objects.select_for_update") as select_for_update:
            select_for_update.return_value.get.return_value = locked_item
            response = temp_products(
                self.request("post", f"/temp-products/{temp_id}/conversion-review/approve", {}),
                product_id=temp_id,
                action="conversion-approve",
            )

        self.assertEqual(response.status_code, 409)
        self.assertFalse(Product.objects.filter(name="并发审核商品").exists())

    def test_formal_product_image_migration_is_disabled(self):
        with tempfile.TemporaryDirectory() as media_root:
            media_root = Path(media_root)
            source = media_root / "products" / "temp" / "test-image.png"
            source.parent.mkdir(parents=True)
            source.write_bytes(b"png")
            product = Product.objects.create(
                name="图片迁移商品",
                category=self.category,
                customization_config={"map_image": "/media/products/temp/test-image.png"},
            )
            ProductMedia.objects.create(product=product, type="image", url="/media/products/temp/test-image.png")
            request = self.factory.post(
                "/upload/move-temp-images",
                {"product_id": str(product.id), "urls": "/media/products/temp/test-image.png"},
            )
            request.auth_user_id = "u-001"
            request.auth_user_name = "用户u-001"
            request.auth_can_use_system_admin = True

            with override_settings(MEDIA_ROOT=media_root, MEDIA_URL="/media/"):
                response = upload(request, kind="move-temp-images")

            self.assertEqual(response.status_code, 405)
            self.assertEqual(self.response_json(response)["code"], "PRODUCT_READ_ONLY")
            self.assertTrue(source.exists())
            product.refresh_from_db()
            self.assertEqual(product.media.get().url, "/media/products/temp/test-image.png")
            self.assertEqual(product.customization_config["map_image"], "/media/products/temp/test-image.png")

    def test_conversion_request_rejects_incomplete_product_data(self):
        created = temp_products(self.request("post", "/temp-products", {"name": "资料不完整商品"}))
        temp_id = self.response_json(created)["data"]["id"]

        response = temp_products(
            self.request("post", f"/temp-products/{temp_id}/conversion-request", {"note": "申请入库"}),
            product_id=temp_id,
            action="conversion-request",
        )

        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.response_json(response)["code"], "TEMP_PRODUCT_REVIEW_FIELDS_REQUIRED")
        self.assertEqual(TempProduct.objects.get(id=temp_id).conversion_status, "temp")
        self.assertFalse(Task.objects.filter(task_type="temp_product_conversion", reference_id=temp_id).exists())

    def test_conversion_request_requires_kingdee_code_but_draft_save_does_not(self):
        payload = self.review_ready_temp_payload("缺少金蝶代码商品")
        payload["kingdee_code"] = ""
        created = temp_products(self.request("post", "/temp-products", payload))
        temp_id = self.response_json(created)["data"]["id"]

        response = temp_products(
            self.request("post", f"/temp-products/{temp_id}/conversion-request", {}),
            product_id=temp_id,
            action="conversion-request",
        )

        self.assertEqual(created.status_code, 201)
        self.assertEqual(response.status_code, 422)
        self.assertIn("金蝶代码", self.response_json(response)["message"])
        self.assertEqual(TempProduct.objects.get(id=temp_id).conversion_status, "temp")

    def test_conversion_request_rejects_product_without_archive_category(self):
        mall_catalog = ProductCatalog.objects.create(name="家具产品", code="review-furniture")
        payload = self.review_ready_temp_payload("已选择商城类目的商品")
        payload.pop("target_category_id")
        payload["target_mall_catalog_id"] = mall_catalog.id
        created = temp_products(self.request("post", "/temp-products", payload))
        temp_id = self.response_json(created)["data"]["id"]

        response = temp_products(
            self.request("post", f"/temp-products/{temp_id}/conversion-request", {"note": "申请入库"}),
            product_id=temp_id,
            action="conversion-request",
        )

        self.assertEqual(response.status_code, 422)
        self.assertIn("完整三级分类", self.response_json(response)["message"])
        self.assertEqual(TempProduct.objects.get(id=temp_id).conversion_status, "temp")
        self.assertFalse(Task.objects.filter(task_type="temp_product_conversion", reference_id=temp_id).exists())

    def test_temp_product_mine_filter_is_scoped_for_managers(self):
        own = temp_products(self.request("post", "/temp-products", {"name": "我的临时商品"}, user_id="u-001"))
        temp_products(self.request("post", "/temp-products", {"name": "他人的临时商品"}, user_id="u-002"))

        response = temp_products(self.request("get", "/temp-products", {"mine": "1"}, user_id="u-001"))
        rows = self.response_json(response)["data"]

        self.assertEqual(response.status_code, 200)
        self.assertEqual([row["id"] for row in rows], [self.response_json(own)["data"]["id"]])

    def test_temp_product_scope_all_requires_product_admin(self):
        own = temp_products(self.request(
            "post", "/temp-products", {"name": "普通用户自己的商品"}, user_id="scope-user", admin=False,
        ))
        other = temp_products(self.request(
            "post", "/temp-products", {"name": "其他用户的商品"}, user_id="scope-other", admin=False,
        ))
        manager = current_user(self.request(
            "get", "/auth/me", user_id="scope-product-manager", admin=False,
        ))
        manager.roles.add(Role.objects.get(code="product_manager"))

        ordinary_response = temp_products(self.request(
            "get", "/temp-products", {"scope": "all"}, user_id="scope-user", admin=False,
        ))
        manager_all_response = temp_products(self.request(
            "get", "/temp-products", {"scope": "all"}, user_id="scope-product-manager", admin=False,
        ))
        manager_mine_response = temp_products(self.request(
            "get", "/temp-products", {"scope": "mine"}, user_id="scope-product-manager", admin=False,
        ))

        self.assertEqual(
            [row["id"] for row in self.response_json(ordinary_response)["data"]],
            [self.response_json(own)["data"]["id"]],
        )
        self.assertEqual(
            {row["id"] for row in self.response_json(manager_all_response)["data"]},
            {self.response_json(own)["data"]["id"], self.response_json(other)["data"]["id"]},
        )
        self.assertEqual(self.response_json(manager_mine_response)["data"], [])

    def test_product_manager_can_edit_another_users_temp_product(self):
        owner = current_user(self.request("get", "/auth/me", user_id="edit-owner", admin=False))
        item = TempProduct.objects.create(name="他人创建的临时商品", created_by=owner)
        manager = current_user(self.request(
            "get", "/auth/me", user_id="edit-product-manager", admin=False,
        ))
        manager.roles.add(Role.objects.get(code="product_manager"))

        denied_detail = temp_products(
            self.request("get", f"/temp-products/{item.id}", user_id="edit-ordinary", admin=False),
            product_id=item.id,
        )
        denied_update = temp_products(
            self.request(
                "put", f"/temp-products/{item.id}", {"name": "普通用户越权修改"},
                user_id="edit-ordinary", admin=False,
            ),
            product_id=item.id,
        )
        allowed_detail = temp_products(
            self.request("get", f"/temp-products/{item.id}", user_id="edit-product-manager", admin=False),
            product_id=item.id,
        )
        allowed_update = temp_products(
            self.request(
                "put", f"/temp-products/{item.id}", {"name": "管理员已修改"},
                user_id="edit-product-manager", admin=False,
            ),
            product_id=item.id,
        )

        self.assertEqual(denied_detail.status_code, 404)
        self.assertEqual(denied_update.status_code, 404)
        self.assertEqual(allowed_detail.status_code, 200)
        self.assertEqual(allowed_update.status_code, 200)
        item.refresh_from_db()
        self.assertEqual(item.name, "管理员已修改")

    def test_temp_product_ids_filter_keeps_visibility_scope(self):
        own = temp_products(self.request("post", "/temp-products", {"name": "本人临时商品"}, user_id="u-001"))
        other = temp_products(self.request("post", "/temp-products", {"name": "他人临时商品"}, user_id="u-002"))
        own_id = self.response_json(own)["data"]["id"]
        other_id = self.response_json(other)["data"]["id"]

        response = temp_products(self.request(
            "get", "/temp-products", {"ids": f"{own_id},{other_id}"}, user_id="u-001", admin=False,
        ))

        self.assertEqual(response.status_code, 200)
        self.assertEqual([row["id"] for row in self.response_json(response)["data"]], [own_id])

    def test_mall_catalog_crud_keeps_two_level_tree_and_inherits_scope(self):
        mall = ProductCatalog.objects.get(code="mall")
        parent_response = catalogs(
            self.request("post", "/product-catalogs/maijie-mall/categories", {
                "name": "渠道产品", "product_scope": "partner", "status": "inactive", "sort_order": 8,
            }),
            mall_categories=True,
        )
        self.assertEqual(parent_response.status_code, 201)
        parent = ProductCatalog.objects.get(id=self.response_json(parent_response)["data"]["id"])
        self.assertEqual(parent.parent_id, mall.id)
        self.assertEqual(parent.product_scope, "partner")
        self.assertEqual(parent.status, "inactive")

        parent.status = "active"
        parent.save(update_fields=["status"])
        child_response = catalogs(
            self.request("post", "/product-catalogs/maijie-mall/categories", {
                "name": "录播设备", "parent_id": parent.id, "product_scope": "own",
            }),
            mall_categories=True,
        )
        child = ProductCatalog.objects.get(id=self.response_json(child_response)["data"]["id"])
        self.assertEqual(child.parent_id, parent.id)
        self.assertEqual(child.product_scope, "partner")

        parent_update = catalogs(
            self.request("put", f"/product-catalogs/maijie-mall/categories/{parent.id}", {
                "name": "渠道产品（更新）", "parent_id": None,
            }),
            catalog_id=parent.id,
            mall_categories=True,
        )
        parent.refresh_from_db()
        self.assertEqual(parent_update.status_code, 200)
        self.assertEqual(parent.parent_id, mall.id)

    def test_temp_product_editor_can_add_third_level_mall_catalog(self):
        user = current_user(self.request("get", "/auth/me", user_id="third-level-editor", admin=False))
        user.roles.add(Role.objects.get(code="salesperson"))
        second = ProductCatalog.objects.get(code="own_multimedia")
        response = catalogs(
            self.request(
                "post",
                "/product-catalogs/maijie-mall/categories",
                {"name": "交互大屏", "parent_id": second.id},
                user_id="third-level-editor",
                admin=False,
            ),
            mall_categories=True,
        )
        self.assertEqual(response.status_code, 201)
        third = ProductCatalog.objects.get(id=self.response_json(response)["data"]["id"])
        self.assertEqual(third.parent_id, second.id)
        self.assertEqual(third.product_scope, second.product_scope)
        self.assertEqual(third.product_type, second.product_type)

        detail = catalogs(
            self.request(
                "get",
                f"/product-catalogs/maijie-mall/categories/{third.id}",
                user_id="third-level-editor",
                admin=False,
            ),
            catalog_id=third.id,
            mall_categories=True,
        )
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(self.response_json(detail)["data"]["id"], third.id)

    def test_mall_catalog_list_can_include_inactive_items(self):
        mall = ProductCatalog.objects.get(code="mall")
        inactive = ProductCatalog.objects.create(
            name="停用分组", code="inactive-test", parent=mall, status="inactive", product_scope="own",
        )
        visible_response = catalogs(
            self.request("get", "/product-catalogs/maijie-mall/categories"), mall_categories=True,
        )
        all_response = catalogs(
            self.request("get", "/product-catalogs/maijie-mall/categories", {"include_inactive": "true"}),
            mall_categories=True,
        )
        self.assertNotIn(inactive.id, [item["id"] for item in self.response_json(visible_response)["data"]])
        self.assertIn(inactive.id, [item["id"] for item in self.response_json(all_response)["data"]])

    def test_mall_catalog_delete_impact_and_migration_cover_all_product_types(self):
        source = ProductCatalog.objects.get(code="own_multimedia")
        target = ProductCatalog.objects.get(code="own_other")
        product = Product.objects.create(
            name="待迁移商品", sku="MIGRATE-001", category=self.category, mall_catalog=source,
        )
        temp_product = TempProduct.objects.create(name="待迁移临时产品", target_mall_catalog=source)

        impact_response = catalogs(
            self.request("get", f"/product-catalogs/maijie-mall/categories/{source.id}/delete-impact"),
            catalog_id=source.id,
            mall_categories=True,
            impact=True,
        )
        impact = self.response_json(impact_response)["data"]
        self.assertEqual(impact["product_count"], 1)
        self.assertEqual(impact["temp_product_count"], 1)
        self.assertTrue(impact["requires_migration"])

        blocked_response = catalogs(
            self.request("delete", f"/product-catalogs/maijie-mall/categories/{source.id}"),
            catalog_id=source.id,
            mall_categories=True,
        )
        self.assertEqual(blocked_response.status_code, 409)

        delete_response = catalogs(
            self.request("delete", f"/product-catalogs/maijie-mall/categories/{source.id}", {
                "target_catalog_id": target.id,
            }),
            catalog_id=source.id,
            mall_categories=True,
        )
        product.refresh_from_db()
        temp_product.refresh_from_db()
        self.assertEqual(delete_response.status_code, 200)
        self.assertEqual(product.mall_catalog_id, target.id)
        self.assertEqual(temp_product.target_mall_catalog_id, target.id)
        self.assertFalse(ProductCatalog.objects.filter(id=source.id).exists())

    def test_missing_resource_returns_structured_404(self):
        response = products(self.request("get", "/products/999999"), product_id=999999)
        payload = self.response_json(response)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(payload["code"], "NOT_FOUND")
        self.assertFalse(payload["success"])

    def test_api_views_delegate_csrf_protection_to_same_origin_middleware(self):
        self.assertTrue(getattr(products, "csrf_exempt", False))
        self.assertTrue(getattr(cart_items, "csrf_exempt", False))

    @patch("maijie_mall_api.views_sales.sync_crm_opportunities")
    def test_solution_audit_history_is_scoped_by_id_and_tracks_changes(self, sync_opportunities):
        user = current_user(self.request("get", "/solutions"))
        first_opportunity = Opportunity.objects.create(
            source_opportunity_id="opp-audit-1",
            name="审计商机一",
            customer_name="审计客户",
            owner=user,
            created_by=user,
        )
        second_opportunity = Opportunity.objects.create(
            source_opportunity_id="opp-audit-2",
            name="审计商机二",
            customer_name="审计客户",
            owner=user,
            created_by=user,
        )
        sync_opportunities.return_value = [first_opportunity.id, second_opportunity.id]
        product = Product.objects.create(
            name="审计互动屏",
            sku="AUDIT-001",
            category=self.category,
            guide_price=100,
            cost_price=60,
            status="active",
        )

        first_response = solutions(self.request("post", "/solutions", {
            "opportunity_id": first_opportunity.id,
            "name": "同名方案",
        }))
        second_response = solutions(self.request("post", "/solutions", {
            "opportunity_id": second_opportunity.id,
            "name": "同名方案",
        }))
        first_id = self.response_json(first_response)["data"]["id"]
        second_id = self.response_json(second_response)["data"]["id"]

        solutions(self.request("put", f"/solutions/{first_id}", {
            "sales_margin_rate": "15",
        }), solution_id=first_id)
        item_response = solution_items(self.request("post", "/solution-items", {
            "solution_id": first_id,
            "product_id": product.id,
            "quantity": 1,
            "classroom_type": "标准教室",
        }))
        item_id = self.response_json(item_response)["data"]["id"]
        solution_items(self.request("put", f"/solution-items/{item_id}", {
            "quantity": 2,
        }), item_id=item_id)
        solutions(self.request("put", f"/solutions/{first_id}", {
            "classroom_configs": {"标准教室": {"count": 1}},
        }), solution_id=first_id)
        solutions(self.request("put", f"/solutions/{first_id}", {
            "classroom_configs": {"标准教室": {"count": 2}},
        }), solution_id=first_id)
        solution_items(self.request("delete", f"/solution-items/{item_id}"), item_id=item_id)
        solutions(
            self.request("delete", f"/solutions/{first_id}/classrooms/标准教室"),
            solution_id=first_id,
            classroom_name="标准教室",
        )
        copy_response = solutions(
            self.request("post", f"/solutions/{first_id}/copy"),
            solution_id=first_id,
            action="copy",
        )
        copy_id = self.response_json(copy_response)["data"]["id"]
        solutions(self.request("delete", f"/solutions/{first_id}"), solution_id=first_id)

        history_response = audit_logs(self.request("get", "/audit-logs", {
            "object_type": "solution",
            "object_id": first_id,
            "page_size": 100,
        }))
        history = self.response_json(history_response)["data"]["items"]
        self.assertTrue(history)
        self.assertTrue(all(item["object_id"] == first_id for item in history))
        self.assertNotIn(second_id, [item["object_id"] for item in history])
        self.assertTrue({
            "create", "update", "create_item", "update_item", "create_classroom", "update_classroom",
            "delete_item", "delete_classroom", "delete",
        }.issubset({item["action"] for item in history}))
        self.assertEqual(AuditLog.objects.filter(object_type="solution", object_id=second_id).count(), 1)
        self.assertEqual(
            list(AuditLog.objects.filter(object_type="solution", object_id=copy_id).values_list("action", flat=True)),
            ["create_version"],
        )

    @patch("maijie_mall_api.views_sales.sync_crm_opportunities")
    def test_solution_totals_are_recalculated(self, sync_opportunities):
        product = Product.objects.create(name="互动屏", sku="MJ-002", category=self.category, guide_price=100, cost_price=60, status="active")
        user_request = self.request("post", "/solutions", {"opportunity_id": 0, "name": "方案 A"})
        from .api_utils import current_user
        user = current_user(user_request)
        opportunity = Opportunity.objects.create(
            source_opportunity_id="opp-totals",
            name="示范校",
            customer_name="第一中学",
            owner=user,
            created_by=user,
        )
        sync_opportunities.return_value = [opportunity.id]
        response = solutions(self.request("post", "/solutions", {"opportunity_id": opportunity.id, "name": "方案 A"}))
        solution_id = self.response_json(response)["data"]["id"]
        item_response = solution_items(self.request("post", "/solution-items", {
            "solution_id": solution_id, "product_id": product.id, "quantity": 3,
            "unit_price": "100", "cost_price": "60", "discount": "0.9", "classroom_type": "标准教室",
        }))
        self.assertEqual(item_response.status_code, 201)
        solution = Solution.objects.get(pk=solution_id)
        self.assertEqual(solution.total_amount, 270)
        self.assertEqual(solution.total_cost, 180)

        update_response = solutions(self.request("put", f"/solutions/{solution_id}", {
            "classroom_configs": {"标准教室": {"count": 4}},
        }), solution_id=solution_id)
        self.assertEqual(update_response.status_code, 200)
        solution.refresh_from_db()
        self.assertEqual(solution.total_cost, 720)
        self.assertEqual(solution.total_amount, 1080)

        exported = export_solution(
            self.request("get", f"/solutions/{solution_id}/export", {"export_type": "internal"}),
            solution_id=solution_id,
        )
        from openpyxl import load_workbook
        sheet = load_workbook(io.BytesIO(exported.content), data_only=True).active
        self.assertEqual(sheet.cell(row=2, column=2).value, "教室数")
        self.assertEqual(sheet.cell(row=3, column=2).value, 4)
        self.assertEqual(sheet.cell(row=3, column=11).value, 1080)
        self.assertEqual(sheet.cell(row=3, column=12).value, 720)
        self.assertEqual(sheet.cell(row=3, column=13).value, 360)
        self.assertEqual(sheet.cell(row=4, column=2).value, 1080)

    @patch("maijie_mall_api.views_sales.sync_crm_opportunities")
    def test_new_solution_item_uses_authoritative_salesperson_price(self, sync_opportunities):
        product = Product.objects.create(
            name="业务员价格样品",
            sku="SALESPERSON-PRICE-001",
            category=self.category,
            guide_price=180,
            cost_price=80,
            a1_price=100,
            salesperson_price=125,
            dealer_price=150,
            status="active",
        )
        user = current_user(self.request("get", "/auth/me", user_id="salesperson-price-owner"))
        opportunity = Opportunity.objects.create(
            source_opportunity_id="opp-salesperson-price",
            name="业务员价格项目",
            customer_name="测试客户",
            owner=user,
            created_by=user,
        )
        sync_opportunities.return_value = [opportunity.id]
        solution_response = solutions(self.request(
            "post",
            "/solutions",
            {"opportunity_id": opportunity.id, "name": "业务员价格方案"},
            user_id=user.auth_user_id,
        ))
        solution_id = self.response_json(solution_response)["data"]["id"]

        item_response = solution_items(self.request(
            "post",
            "/solution-items",
            {
                "solution_id": solution_id,
                "product_id": product.id,
                "quantity": 1,
                "snapshot_json": {"salesperson_price": 999999},
            },
            user_id=user.auth_user_id,
        ))

        self.assertEqual(item_response.status_code, 201, self.response_json(item_response))
        item = SolutionItem.objects.get(pk=self.response_json(item_response)["data"]["id"])
        self.assertEqual(item.actual_factory_unit_price, Decimal("125.00"))
        self.assertEqual(item.snapshot_json["salesperson_price"], 125.0)

    @patch("maijie_mall_api.views_sales.sync_crm_opportunities")
    def test_new_solution_item_preserves_zero_salesperson_price(self, sync_opportunities):
        product = Product.objects.create(
            name="零价样品",
            sku="SALESPERSON-PRICE-ZERO",
            category=self.category,
            guide_price=180,
            a1_price=100,
            salesperson_price=0,
            dealer_price=150,
            status="active",
        )
        user = current_user(self.request("get", "/auth/me", user_id="zero-salesperson-price-owner"))
        opportunity = Opportunity.objects.create(
            source_opportunity_id="opp-zero-salesperson-price",
            name="零价样品项目",
            customer_name="测试客户",
            owner=user,
            created_by=user,
        )
        sync_opportunities.return_value = [opportunity.id]
        solution_response = solutions(self.request(
            "post",
            "/solutions",
            {"opportunity_id": opportunity.id, "name": "零价样品方案"},
            user_id=user.auth_user_id,
        ))
        solution_id = self.response_json(solution_response)["data"]["id"]

        item_response = solution_items(self.request(
            "post",
            "/solution-items",
            {"solution_id": solution_id, "product_id": product.id, "quantity": 1},
            user_id=user.auth_user_id,
        ))

        self.assertEqual(item_response.status_code, 201, self.response_json(item_response))
        item = SolutionItem.objects.get(pk=self.response_json(item_response)["data"]["id"])
        self.assertEqual(item.actual_factory_unit_price, Decimal("0.00"))
        self.assertEqual(item.snapshot_json["salesperson_price"], 0.0)

    @patch("maijie_mall_api.views_sales.sync_crm_opportunities")
    def test_new_solution_item_falls_back_to_a1_when_salesperson_price_is_missing(self, sync_opportunities):
        product = Product.objects.create(
            name="未配置业务员价样品",
            sku="SALESPERSON-PRICE-MISSING",
            category=self.category,
            a1_price=100,
            salesperson_price=None,
            dealer_price=150,
            status="active",
        )
        user = current_user(self.request("get", "/auth/me", user_id="missing-salesperson-price-owner"))
        opportunity = Opportunity.objects.create(
            source_opportunity_id="opp-missing-salesperson-price",
            name="未配置业务员价项目",
            customer_name="测试客户",
            owner=user,
            created_by=user,
        )
        sync_opportunities.return_value = [opportunity.id]
        solution_response = solutions(self.request(
            "post",
            "/solutions",
            {"opportunity_id": opportunity.id, "name": "未配置业务员价方案"},
            user_id=user.auth_user_id,
        ))
        solution_id = self.response_json(solution_response)["data"]["id"]

        item_response = solution_items(self.request(
            "post",
            "/solution-items",
            {"solution_id": solution_id, "product_id": product.id, "quantity": 1},
            user_id=user.auth_user_id,
        ))

        self.assertEqual(item_response.status_code, 201, self.response_json(item_response))
        item = SolutionItem.objects.get(pk=self.response_json(item_response)["data"]["id"])
        self.assertEqual(item.actual_factory_unit_price, Decimal("100.00"))
        self.assertIsNone(item.snapshot_json["salesperson_price"])

    def test_solution_list_export_for_product_business_contains_product_sheet_only(self):
        from openpyxl import load_workbook

        owner = AppUser.objects.create(auth_user_id="product-export-owner", name="产品导出负责人")
        opportunity = Opportunity.objects.create(
            name="产品导出项目", customer_name="导出客户", owner=owner, order_type="产品销售",
        )
        solution = Solution.objects.create(opportunity=opportunity, name="产品导出方案", created_by=owner)
        product = Product.objects.create(
            name="产品导出屏简称", full_name="产品导出屏完整名称",
            sku="EXPORT-PRODUCT-001", category=self.category,
            guide_price=1200, cost_price=800,
        )
        SolutionItem.objects.create(
            solution=solution, product=product, snapshot_json={"name": product.name, "model": "EX-1", "unit": "台"},
            quantity=2, a1_unit_price=800, dealer_unit_price=1000, actual_factory_unit_price=900,
            bid_unit_price=1000, subtotal=2000,
        )

        response = export_solution(
            self.request(
                "get", f"/exports/solutions/{solution.id}", {"sections": "products"},
                user_id=owner.auth_user_id,
            ),
            solution_id=solution.id,
        )

        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(io.BytesIO(response.content), data_only=False)
        self.assertEqual(workbook.sheetnames, ["产品清单"])
        sheet = workbook["产品清单"]
        self.assertEqual(
            [sheet.cell(row=2, column=index).value for index in range(1, 11)],
            ["序号", "设备名称", "参数", "数量", "单位", "品牌", "报价单价", "报价总价", "图片", "型号"],
        )
        self.assertEqual(sheet.cell(row=3, column=2).value, "产品导出屏完整名称")
        self.assertEqual(sheet.cell(row=3, column=7).value, 900)
        self.assertEqual(sheet.cell(row=3, column=8).value, "=D3*G3")
        self.assertEqual(sheet.cell(row=4, column=1).value, "合计")
        self.assertEqual(sheet.cell(row=4, column=8).value, "=SUM(H3:H3)")

    def test_product_export_uses_auxiliary_costs_for_sales_margin(self):
        from openpyxl import load_workbook

        owner = AppUser.objects.create(auth_user_id="product-export-fee-owner", name="产品费用导出负责人")
        opportunity = Opportunity.objects.create(
            name="产品费用导出项目", customer_name="费用导出客户", owner=owner, order_type="产品销售",
        )
        solution = Solution.objects.create(
            opportunity=opportunity,
            name="产品费用导出方案",
            created_by=owner,
            auxiliary_fees={
                "distanceKm": 10,
                "freightUnitPrice": 2,
                "pricing": {
                    "unloading": {"basis": "weight", "weightUnitPrice": 1},
                    "upstairs": {"basis": "volume", "volumeUnitPrice": 3, "floors": 2},
                },
                "items": [
                    {"key": "freight", "responsibility": "solution", "amount": 0},
                    {"key": "unloading", "responsibility": "solution", "amount": 0},
                    {"key": "upstairs", "responsibility": "solution", "amount": 0},
                    {"key": "installation", "responsibility": "solution", "amount": 100},
                    {"key": "debugging", "responsibility": "solution", "amount": 50},
                ],
            },
        )
        product = Product.objects.create(name="带辅助费用产品", sku="EXPORT-FEE-001", category=self.category)
        SolutionItem.objects.create(
            solution=solution,
            product=product,
            snapshot_json={
                "name": product.name,
                "model": "EX-FEE",
                "unit": "台",
                "archive_parameters": [
                    {"key": "weight_kg", "value": "10 kg"},
                    {"key": "volume_m3", "value": "2 m3"},
                ],
            },
            quantity=2,
            a1_unit_price=800,
            dealer_unit_price=1000,
            actual_factory_unit_price=900,
            bid_unit_price=1000,
            subtotal=2000,
        )

        response = export_solution(
            self.request("get", f"/exports/solutions/{solution.id}", {
                "sections": "products", "product_field_mode": "full",
            }, user_id=owner.auth_user_id),
            solution_id=solution.id,
        )

        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(io.BytesIO(response.content), data_only=False)
        sheet = workbook["产品清单"]
        self.assertEqual(sheet.cell(row=2, column=11).value, "辅助费用")
        self.assertEqual(sheet.cell(row=2, column=12).value, "成本小计")
        self.assertEqual(sheet.cell(row=3, column=11).value, 62)
        self.assertEqual(sheet.cell(row=3, column=12).value, "=(I3+K3)*H3")
        self.assertEqual(sheet.cell(row=3, column=13).value, 900)
        self.assertEqual(sheet.cell(row=3, column=14).value, "=IFERROR((M3*H3-L3)/(M3*H3)*100,0)")
        self.assertEqual(sheet.cell(row=4, column=11).value, "=SUMPRODUCT(K3:K3,H3:H3)")
        self.assertEqual(sheet.cell(row=4, column=12).value, "=SUM(L3:L3)")
        self.assertEqual(sheet.cell(row=4, column=14).value, "=IFERROR((M4-L4)/M4*100,0)")

    def test_product_full_export_includes_ownership_and_embeds_image(self):
        from openpyxl import load_workbook

        owner = AppUser.objects.create(auth_user_id="product-export-image-owner", name="产品图片导出负责人")
        opportunity = Opportunity.objects.create(
            name="产品图片导出项目", customer_name="图片导出客户", owner=owner, order_type="产品销售",
        )
        solution = Solution.objects.create(opportunity=opportunity, name="产品图片导出方案", created_by=owner)
        product = Product.objects.create(
            name="带图片产品简称", full_name="带图片产品完整名称",
            sku="EXPORT-IMAGE-001", category=self.category, brand="优学时代",
        )
        SolutionItem.objects.create(
            solution=solution,
            product=product,
            snapshot_json={"name": product.name, "model": "IMAGE-1", "unit": "台"},
            quantity=1,
            a1_unit_price=100,
            dealer_unit_price=120,
            actual_factory_unit_price=150,
            bid_unit_price=120,
        )

        with tempfile.TemporaryDirectory() as media_root:
            image_path = Path(media_root) / "products" / "export-image.png"
            image_path.parent.mkdir(parents=True)
            Image.new("RGB", (24, 18), (30, 100, 200)).save(image_path, format="PNG")
            ProductMedia.objects.create(product=product, type="image", url="/media/products/export-image.png")
            with override_settings(MEDIA_ROOT=media_root, MEDIA_URL="/media/"):
                response = export_solution(
                    self.request("get", f"/exports/solutions/{solution.id}", {
                        "sections": "products", "product_field_mode": "full",
                    }, user_id=owner.auth_user_id),
                    solution_id=solution.id,
                )

        self.assertEqual(response.status_code, 200)
        sheet = load_workbook(io.BytesIO(response.content), data_only=False)["产品清单"]
        headers = [sheet.cell(row=2, column=index).value for index in range(1, sheet.max_column + 1)]
        ownership_column = headers.index("产品属性") + 1
        image_column = headers.index("图片") + 1
        self.assertEqual(sheet.cell(row=3, column=2).value, "带图片产品完整名称")
        self.assertEqual(sheet.cell(row=3, column=ownership_column).value, "自有")
        self.assertIsNone(sheet.cell(row=3, column=image_column).value)
        self.assertEqual(len(sheet._images), 1)
        self.assertEqual(sheet._images[0].anchor._from.col, image_column - 1)

    def test_project_export_uses_product_full_name_for_equipment_name(self):
        from openpyxl import load_workbook

        owner = AppUser.objects.create(auth_user_id="project-full-name-owner", name="项目导出负责人")
        opportunity = Opportunity.objects.create(
            name="产品全名导出项目", customer_name="导出客户", owner=owner, order_type="项目销售",
        )
        solution = Solution.objects.create(
            opportunity=opportunity,
            name="产品全名导出方案",
            created_by=owner,
            classroom_configs={
                "第一教室": {
                    "count": 1,
                    "categories": [{
                        "key": "equipment", "code": "一、", "name": "设备",
                        "children": [{"key": "display", "code": "1.1", "name": "显示设备"}],
                    }],
                },
            },
        )
        product = Product.objects.create(
            name="项目产品简称",
            full_name="项目产品完整名称",
            sku="PROJECT-FULL-NAME-001",
            category=self.category,
            brand="迈杰",
            model="FULL-NAME-1",
        )
        SolutionItem.objects.create(
            solution=solution,
            product=product,
            classroom_type="第一教室",
            snapshot_json={
                "name": product.name,
                "model": product.model,
                "brand": product.brand,
                "unit": "台",
                "classroom_category": {
                    "group_key": "equipment", "group_name": "设备",
                    "child_key": "display", "child_name": "显示设备",
                },
            },
            quantity=1,
            a1_unit_price=100,
            dealer_unit_price=120,
            actual_factory_unit_price=150,
            bid_unit_price=180,
        )

        response = export_solution(
            self.request(
                "get",
                f"/exports/solutions/{solution.id}",
                {"sections": "products,classrooms", "parameter_type": "scheme"},
                user_id=owner.auth_user_id,
            ),
            solution_id=solution.id,
        )

        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(io.BytesIO(response.content), data_only=False)
        classroom_names = [cell.value for cell in workbook["第一教室"]["B"]]
        summary_names = [cell.value for cell in workbook["产品汇总清单"]["B"]]
        self.assertIn("项目产品完整名称", classroom_names)
        self.assertIn("项目产品完整名称", summary_names)
        self.assertNotIn("项目产品简称", classroom_names)
        self.assertNotIn("项目产品简称", summary_names)

    def test_product_solution_total_uses_salesperson_quote_and_auxiliary_fees(self):
        owner = AppUser.objects.create(auth_user_id="product-total-owner", name="产品报价负责人")
        opportunity = Opportunity.objects.create(
            name="产品总价项目", customer_name="总价客户", owner=owner, created_by=owner, order_type="产品销售",
        )
        solution = Solution.objects.create(
            opportunity=opportunity,
            name="产品总价方案",
            created_by=owner,
            review_status="approved",
            is_current=True,
            auxiliary_fees={
                "distanceKm": 1,
                "freightUnitPrice": 10,
                "items": [{"key": "freight", "enabled": True, "responsibility": "solution"}],
            },
        )
        product = Product.objects.create(name="带运费产品", sku="PRODUCT-TOTAL-001", category=self.category)
        SolutionItem.objects.create(
            solution=solution,
            product=product,
            snapshot_json={
                "name": product.name,
                "model": "TOTAL-1",
                "unit": "台",
                "archive_parameters": [{"key": "volume_m3", "value": "1 m3"}],
            },
            quantity=1,
            a1_unit_price=100,
            dealer_unit_price=120,
            actual_factory_unit_price=150,
            bid_unit_price=120,
        )

        _recalculate(solution)
        solution.refresh_from_db()

        self.assertEqual(solution.total_cost, Decimal("110.00"))
        self.assertEqual(solution.total_amount, Decimal("160.00"))
        self.assertEqual(opportunity.solution_amount, Decimal("160.00"))

    def test_product_export_keeps_omitted_salesperson_quote_empty(self):
        from openpyxl import load_workbook

        owner = AppUser.objects.create(auth_user_id="product-empty-quote-owner", name="产品空报价负责人")
        opportunity = Opportunity.objects.create(
            name="产品空报价项目", customer_name="空报价客户", owner=owner, order_type="产品销售",
        )
        solution = Solution.objects.create(opportunity=opportunity, name="产品空报价方案", created_by=owner)
        product = Product.objects.create(name="导入空报价产品", sku="PRODUCT-EMPTY-001", category=self.category)
        SolutionItem.objects.create(
            solution=solution,
            product=product,
            snapshot_json={"name": product.name, "model": "EMPTY-1", "unit": "台", "import_source": "excel"},
            quantity=1,
            a1_unit_price=100,
            dealer_unit_price=120,
            actual_factory_unit_price=None,
            bid_unit_price=None,
        )

        response = export_solution(
            self.request("get", f"/exports/solutions/{solution.id}", {
                "sections": "products", "product_field_mode": "full",
            }, user_id=owner.auth_user_id),
            solution_id=solution.id,
        )

        sheet = load_workbook(io.BytesIO(response.content), data_only=False)["产品清单"]
        self.assertIsNone(sheet.cell(row=3, column=13).value)
        self.assertEqual(sheet.cell(row=3, column=14).value, "=IFERROR((M3*H3-L3)/(M3*H3)*100,0)")

    def test_solution_list_export_can_use_current_user_working_draft(self):
        from openpyxl import load_workbook

        owner = AppUser.objects.create(auth_user_id="draft-export-owner", name="草稿导出负责人")
        opportunity = Opportunity.objects.create(
            name="草稿导出项目", customer_name="导出客户", owner=owner, order_type="产品销售",
        )
        solution = Solution.objects.create(opportunity=opportunity, name="持久化方案", created_by=owner)
        product = Product.objects.create(name="正式产品名称", sku="EXPORT-DRAFT-001", category=self.category, cost_price=800)
        SolutionWorkingDraft.objects.create(
            solution=solution,
            user=owner,
            payload={
                "name": "当前工作草稿",
                "items": [{
                    "id": 1, "product_id": product.id, "snapshot_json": {"name": "草稿显示名称", "model": "DRAFT-1", "unit": "台"},
                    "quantity": 3, "a1_unit_price": 700, "dealer_unit_price": 900,
                    "actual_factory_unit_price": 850, "bid_unit_price": 900, "budget_audit_margin_rate": 0,
                    "bid_adjustment": 0, "classroom_type": "未分组", "remark": "草稿备注",
                }],
            },
        )

        response = export_solution(
            self.request(
                "get", f"/exports/solutions/{solution.id}",
                {
                    "sections": "products", "product_field_mode": "full", "use_working_draft": "1",
                }, user_id=owner.auth_user_id,
            ),
            solution_id=solution.id,
        )

        self.assertEqual(response.status_code, 200)
        sheet = load_workbook(io.BytesIO(response.content), data_only=True)["产品清单"]
        self.assertEqual(sheet.cell(row=2, column=1).value, "序号")
        self.assertEqual(sheet.cell(row=3, column=2).value, "正式产品名称")
        self.assertEqual(sheet.cell(row=3, column=8).value, 3)

    def test_solution_list_export_for_project_business_uses_classroom_sheets_and_fixed_columns(self):
        from openpyxl import load_workbook

        owner = AppUser.objects.create(auth_user_id="project-export-owner", name="项目导出负责人")
        opportunity = Opportunity.objects.create(
            name="项目导出项目", customer_name="导出客户", owner=owner, order_type="项目销售",
        )
        solution = Solution.objects.create(
            opportunity=opportunity,
            name="项目导出方案",
            created_by=owner,
            classroom_configs={
                "一号教室": {
                    "count": 2,
                    "categories": [
                        {
                            "key": "equipment", "code": "一、", "name": "设备",
                            "children": [
                                {"key": "display", "code": "1.1", "name": "显示设备"},
                                {"key": "computer", "code": "1.2", "name": "电脑设备"},
                            ],
                        },
                        {"key": "system-integration", "code": "二、", "name": "系统集成", "children": []},
                        {"key": "furniture", "code": "三、", "name": "家具", "children": []},
                    ],
                },
                "二号教室": {"count": 1},
            },
        )
        # The editor displays classrooms by the first occurrence of their
        # product rows, independently of classroom-config insertion order.
        solution.classroom_configs = {
            "二号教室": solution.classroom_configs["二号教室"],
            "一号教室": solution.classroom_configs["一号教室"],
        }
        solution.save(update_fields=["classroom_configs"])
        display_one = Product.objects.create(name="显示产品一", sku="EXPORT-PROJECT-001", category=self.category, cost_price=100)
        display_two = Product.objects.create(name="显示产品二", sku="EXPORT-PROJECT-002", category=self.category, cost_price=120)
        computer = Product.objects.create(name="电脑产品", sku="EXPORT-PROJECT-003", category=self.category, cost_price=200)
        second_room = Product.objects.create(name="二号产品", sku="EXPORT-PROJECT-004", category=self.category, cost_price=300)
        rows = [
            (display_one, "一号教室", "display", "显示设备", None),
            (display_two, "一号教室", "display", "显示设备", None),
            (computer, "一号教室", "computer", "电脑设备", None),
            (None, "一号教室", "", "", "wiring-accessories"),
            (None, "一号教室", "", "", "installation-debugging"),
            (second_room, "二号教室", "computer", "电脑设备", None),
        ]
        for index, (product, classroom, child_key, child_name, fixed_key) in enumerate(rows):
            group_key = "system-integration" if fixed_key else "equipment"
            SolutionItem.objects.create(
                solution=solution, product=product, classroom_type=classroom,
                snapshot_json={
                    "name": product.name if product else ("线材附件" if fixed_key == "wiring-accessories" else "安装调试"),
                    "model": "定制" if fixed_key else "EX-P",
                    "brand": "定制" if fixed_key else "迈杰",
                    "unit": "项" if fixed_key else "台",
                    "classroom_fixed_item": fixed_key,
                    "classroom_category": {
                        "group_key": group_key,
                        "group_name": "系统集成" if fixed_key else "设备",
                        "child_key": child_key,
                        "child_name": child_name,
                    },
                    "archive_parameters": [{"scheme": "方案值", "tender": "招标值", "bid": "投标值"}],
                },
                quantity=2 if index == 0 else 1,
                a1_unit_price=product.cost_price if product else 0,
                dealer_unit_price=180 if index == 0 else (product.cost_price if product else 50),
                actual_factory_unit_price=product.cost_price if product else 50,
                bid_unit_price=180 if index == 0 else (product.cost_price if product else 50),
                budget_audit_margin_rate=10 if index == 0 else 0,
                subtotal=product.cost_price if product else 50,
            )

        response = export_solution(
            self.request(
                "get", f"/exports/solutions/{solution.id}",
                {"sections": "products", "classroom": ["一号教室"], "parameter_type": "tender"},
                user_id=owner.auth_user_id,
            ),
            solution_id=solution.id,
        )

        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(io.BytesIO(response.content), data_only=False)
        from .test_manual_auxiliary_fees import excel_cell_value
        # openpyxl writes formulas without cached Excel results. Evaluate the
        # actual workbook formulas before asserting this export's data layout.
        for worksheet in workbook:
            for row in worksheet:
                for cell in row:
                    if cell.data_type == "f":
                        cell.value = excel_cell_value(worksheet, cell.coordinate)
        self.assertEqual(
            workbook.sheetnames,
            ["一号教室", "二号教室", "产品汇总清单", "教室列表清单"],
        )
        sheet = workbook["一号教室"]
        self.assertEqual(sheet.cell(row=1, column=1).value, "一号教室")
        self.assertEqual(
            [sheet.cell(row=2, column=index).value for index in range(1, 11)],
            ["序号", "设备名称", "参数", "数量", "单位", "品牌", "预算单价", "预算总价", "图片", "型号"],
        )
        self.assertEqual(sheet.cell(row=3, column=1).value, "一、通用设备")
        self.assertEqual(sheet.cell(row=4, column=1).value, "1.0未分类")
        self.assertEqual(sheet.cell(row=5, column=1).value, 1)
        self.assertEqual(sheet.cell(row=6, column=1).value, "1.1显示设备")
        self.assertEqual(sheet.cell(row=7, column=1).value, 1)
        self.assertEqual(sheet.cell(row=8, column=1).value, 2)
        self.assertEqual(sheet.cell(row=7, column=3).value, "1.招标值")
        self.assertEqual(sheet.cell(row=7, column=7).value, 200)
        self.assertEqual(sheet.cell(row=7, column=8).value, 400)
        self.assertEqual(sheet.cell(row=9, column=1).value, "三、系统集成")
        self.assertEqual(sheet.cell(row=10, column=3).value, "1.设备安装、连接、系统集成过程中所需附件、线材等")
        self.assertEqual(sheet.cell(row=10, column=5).value, "项")
        self.assertIn("软硬件联调", sheet.cell(row=11, column=3).value)
        values = [sheet.cell(row=row, column=1).value for row in range(1, sheet.max_row + 1)]
        self.assertNotIn("四、家具", values)
        self.assertEqual(
            [sheet.cell(row=sheet.max_row, column=index).value for index in range(1, 11)],
            ["合计", None, None, None, None, None, None, 820.0, None, None],
        )
        summary_sheet = workbook["产品汇总清单"]
        self.assertEqual(
            [summary_sheet.cell(row=2, column=index).value for index in range(1, 11)],
            ["序号", "设备名称", "参数", "数量", "单位", "品牌", "预算单价", "预算总价", "图片", "型号"],
        )
        display_summary = next(
            row for row in summary_sheet.iter_rows(min_row=3, values_only=True)
            if row[1] == "显示产品一"
        )
        self.assertEqual(display_summary[3], 4)
        self.assertEqual(display_summary[7], 800)
        classroom_sheet = workbook["教室列表清单"]
        self.assertEqual(
            [classroom_sheet.cell(row=2, column=index).value for index in range(1, 15)],
            [
                "序号", "教室名称", "教室数量", "教室号", "单间预算价", "预算价合计",
                "单间设备金额", "设备总金额", "单间家具金额", "家具总金额",
                "单间装修金额", "装修总金额", "单间服务金额", "服务总金额",
            ],
        )
        self.assertEqual(classroom_sheet.cell(row=3, column=2).value, "一号教室")
        self.assertEqual(classroom_sheet.cell(row=3, column=3).value, 2)
        self.assertEqual(classroom_sheet.cell(row=3, column=5).value, 820)
        self.assertEqual(classroom_sheet.cell(row=3, column=6).value, 1640)
        self.assertEqual(
            [classroom_sheet.cell(row=3, column=index).value for index in range(7, 15)],
            [720, 1440, 0, 0, 0, 0, 100, 200],
        )
        self.assertEqual(
            [classroom_sheet.cell(row=4, column=index).value for index in range(7, 15)],
            [300, 300, 0, 0, 0, 0, 0, 0],
        )
        self.assertNotIn(
            "实际出厂价合计",
            [classroom_sheet.cell(row=2, column=index).value for index in range(1, classroom_sheet.max_column + 1)],
        )

    @patch("maijie_mall_api.product_source.request_product_image")
    def test_project_export_embeds_archive_image_and_sanitizes_sheet_names(self, request_product_image):
        from openpyxl import load_workbook

        image_stream = io.BytesIO()
        Image.new("RGB", (40, 30), "white").save(image_stream, format="PNG")
        request_product_image.return_value = {
            "body": image_stream.getvalue(),
            "content_type": "image/png",
            "content_length": str(len(image_stream.getvalue())),
        }
        owner = AppUser.objects.create(auth_user_id="project-image-export-owner", name="图片导出负责人")
        opportunity = Opportunity.objects.create(
            name="图片导出项目", customer_name="图片客户", owner=owner, order_type="项目销售",
        )
        first_room = "超长教室名称超长教室名称超长教室名称超长教室名称/一"
        second_room = "超长教室名称超长教室名称超长教室名称超长教室名称?一"
        solution = Solution.objects.create(
            opportunity=opportunity,
            name="图片导出方案",
            created_by=owner,
            classroom_configs={first_room: {"count": 1}, second_room: {"count": 1}},
        )
        product = Product.objects.create(
            product_archive_id=99001,
            name="互动显示屏",
            sku="EXPORT-IMAGE-001",
            category=self.category,
            archive_parameters=[{"scheme": "方案图片参数", "tender": "招标图片参数", "bid": "投标图片参数"}],
        )
        SolutionItem.objects.create(
            solution=solution,
            product=product,
            classroom_type=first_room,
            snapshot_json={"name": product.name, "model": "IMG-1", "unit": "台"},
            quantity=1,
            dealer_unit_price=100,
            bid_unit_price=100,
        )

        response = export_solution(
            self.request("get", f"/exports/solutions/{solution.id}", {
                "sections": "products,classrooms",
                "parameter_type": "bid",
            }, user_id=owner.auth_user_id),
            solution_id=solution.id,
        )

        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(io.BytesIO(response.content), data_only=True)
        self.assertEqual(len(workbook.sheetnames), 4)
        self.assertTrue(all(len(name) <= 31 for name in workbook.sheetnames))
        self.assertEqual(len(set(workbook.sheetnames)), 4)
        self.assertTrue(all(not re.search(r"[\\/*?:\[\]]", name) for name in workbook.sheetnames))
        sheet = workbook[workbook.sheetnames[0]]
        self.assertEqual(sheet.cell(row=5, column=3).value, "1.投标图片参数")
        self.assertEqual(len(sheet._images), 1)
        image_anchor = sheet._images[0].anchor
        self.assertEqual(image_anchor._from.col, 8)
        self.assertEqual(image_anchor._from.row, 4)
        self.assertGreater(image_anchor._from.colOff, 0)
        self.assertGreater(image_anchor._from.rowOff, 0)
        request_product_image.assert_called_once_with(99001, variant="thumbnail", slot="cover")

    def test_project_export_uses_working_draft_category_configuration(self):
        from openpyxl import load_workbook

        owner = AppUser.objects.create(auth_user_id="field-export-owner", name="字段导出负责人")
        opportunity = Opportunity.objects.create(
            name="字段导出项目", customer_name="字段客户", owner=owner, order_type="项目销售",
        )
        solution = Solution.objects.create(
            opportunity=opportunity,
            name="字段导出方案",
            created_by=owner,
            classroom_configs={"持久化教室": {"count": 1}},
        )
        product = Product.objects.create(name="字段产品", sku="EXPORT-FIELDS-001", category=self.category, cost_price=100)
        SolutionWorkingDraft.objects.create(
            solution=solution,
            user=owner,
            payload={
                "name": "草稿字段方案",
                "items": [{
                    "id": 100,
                    "product_id": product.id,
                    "snapshot_json": {
                        "name": product.name,
                        "model": "EX-F",
                        "unit": "台",
                        "archive_parameters": [{"scheme": "", "tender": "草稿招标参数", "bid": "草稿投标参数"}],
                        "classroom_category": {
                            "group_key": "furniture", "group_name": "家具", "child_key": "", "child_name": "",
                        },
                    },
                    "quantity": 2,
                    "a1_unit_price": 100,
                    "dealer_unit_price": 120,
                    "actual_factory_unit_price": 110,
                    "bid_unit_price": 120,
                    "budget_audit_margin_rate": 0,
                    "classroom_type": "草稿教室",
                }],
                "roomCounts": {"草稿教室": 3},
                "roomCategoryConfigs": {
                    "草稿教室": [
                        {"key": "furniture", "code": "三、", "name": "家具", "children": []},
                        {"key": "environment", "code": "四、", "name": "环境设备", "children": []},
                    ],
                },
                "roomDeletedFixedItems": {"草稿教室": ["wiring-accessories"]},
            },
        )

        response = export_solution(
            self.request(
                "get", f"/exports/solutions/{solution.id}", {
                    "sections": "products,classrooms",
                    "use_working_draft": "1",
                    "parameter_type": "scheme",
                }, user_id=owner.auth_user_id,
            ),
            solution_id=solution.id,
        )

        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(io.BytesIO(response.content), data_only=True)
        self.assertEqual(workbook.sheetnames, ["草稿教室", "产品汇总清单", "教室列表清单"])
        sheet = workbook["草稿教室"]
        self.assertEqual(sheet.cell(row=1, column=1).value, "草稿教室")
        self.assertEqual(sheet.cell(row=2, column=1).value, "序号")
        self.assertNotIn(
            "价格敏感属性",
            [sheet.cell(row=2, column=index).value for index in range(1, sheet.max_column + 1)],
        )
        self.assertEqual(sheet.cell(row=3, column=1).value, "四、家具")
        self.assertEqual(sheet.cell(row=4, column=2).value, "字段产品")
        self.assertIsNone(sheet.cell(row=4, column=3).value)
        self.assertNotIn("五、环境建设", [sheet.cell(row=row, column=1).value for row in range(1, sheet.max_row + 1)])

    def test_product_business_export_field_selection_remains_supported(self):
        from openpyxl import load_workbook

        owner = AppUser.objects.create(auth_user_id="product-field-export-owner", name="产品字段导出负责人")
        opportunity = Opportunity.objects.create(
            name="产品字段导出项目", customer_name="字段客户", owner=owner, order_type="产品销售",
        )
        solution = Solution.objects.create(
            opportunity=opportunity, name="产品字段导出方案", created_by=owner,
        )
        product = Product.objects.create(
            name="字段产品", sku="EXPORT-PRODUCT-FIELDS-001", category=self.category, cost_price=100,
            archive_parameters=[{"scheme": "方案字段参数", "tender": "招标字段参数", "bid": "投标字段参数"}],
        )
        SolutionItem.objects.create(
            solution=solution, product=product,
            snapshot_json={"name": product.name, "model": "EX-F", "unit": "台"},
            quantity=2, a1_unit_price=100, dealer_unit_price=120,
            actual_factory_unit_price=110, bid_unit_price=120, subtotal=240,
        )

        response = export_solution(
            self.request("get", f"/exports/solutions/{solution.id}", {
                "sections": "products",
                "product_field_mode": "full",
                "product_fields": ["product_name", "parameter", "quantity", "cost_subtotal"],
                "parameter_type": "tender",
            }, user_id=owner.auth_user_id),
            solution_id=solution.id,
        )

        self.assertEqual(response.status_code, 200)
        sheet = load_workbook(io.BytesIO(response.content), data_only=True)["产品清单"]
        self.assertEqual(sheet.cell(row=1, column=1).value, "产品报价单")
        self.assertEqual(sheet.cell(row=2, column=1).value, "产品名称")
        self.assertEqual(
            [sheet.cell(row=2, column=index).value for index in range(1, 5)],
            ["产品名称", "参数", "数量", "成本小计"],
        )
        self.assertEqual(sheet.cell(row=3, column=1).value, "字段产品")
        self.assertEqual(sheet.cell(row=3, column=2).value, "1.招标字段参数")
        self.assertEqual(sheet.cell(row=3, column=3).value, 2)

        full_response = export_solution(
            self.request("get", f"/exports/solutions/{solution.id}", {
                "sections": "products", "product_field_mode": "full",
                "parameter_type": "scheme",
            }, user_id=owner.auth_user_id),
            solution_id=solution.id,
        )
        full_sheet = load_workbook(io.BytesIO(full_response.content), data_only=True)["产品清单"]
        full_headers = [full_sheet.cell(row=2, column=index).value for index in range(1, full_sheet.max_column + 1)]
        self.assertIn("参数", full_headers)
        self.assertIn("产品属性", full_headers)
        self.assertIn("图片", full_headers)
        self.assertIn("业务员报价", full_headers)
        self.assertNotIn("总数量", full_headers)
        self.assertNotIn("拟预算价", full_headers)
        self.assertNotIn("尾差调整", full_headers)
        self.assertNotIn("方案小计", full_headers)
        self.assertNotIn("实际出厂价", full_headers)
        self.assertNotIn("价格敏感属性", full_headers)
        self.assertNotIn("选购详情", full_headers)

    @patch("maijie_mall_api.views_sales.sync_crm_opportunities")
    def test_solution_item_merges_cart_customization_with_product_snapshot(self, sync_opportunities):
        product = Product.objects.create(
            name="定制互动屏",
            sku="MJ-CUSTOM-001",
            category=self.category,
            guide_price=1000,
            cost_price=600,
            status="active",
        )
        user = current_user(self.request("get", "/solutions"))
        opportunity = Opportunity.objects.create(
            source_opportunity_id="opp-cart-import",
            name="购物车导入商机",
            customer_name="测试学校",
            owner=user,
            created_by=user,
        )
        solution = Solution.objects.create(opportunity=opportunity, name="购物车导入方案", created_by=user)
        sync_opportunities.return_value = [opportunity.id]

        response = solution_items(self.request("post", "/solution-items", {
            "solution_id": solution.id,
            "product_id": product.id,
            "quantity": 2,
            "unit_price": "1000",
            "classroom_type": "标准教室",
            "snapshot_json": {
                "sku_attrs": "尺寸: 86英寸",
                "customization": {"summary": "校徽定制"},
            },
        }))
        item = solution.items.get()

        self.assertEqual(response.status_code, 201)
        self.assertEqual(item.snapshot_json["name"], "定制互动屏")
        self.assertEqual(item.snapshot_json["sku_attrs"], "尺寸: 86英寸")
        self.assertEqual(item.snapshot_json["customization"]["summary"], "校徽定制")
        self.assertEqual(item.cost_price, 600)

    @patch("maijie_mall_api.views_sales.sync_crm_opportunities")
    def test_solution_endpoints_follow_current_crm_visibility(self, sync_opportunities):
        user = current_user(self.request("get", "/solutions"))
        visible_opportunity = Opportunity.objects.create(
            source_opportunity_id="opp-visible",
            name="可见商机",
            customer_name="可见客户",
            owner=user,
            created_by=user,
        )
        hidden_opportunity = Opportunity.objects.create(
            source_opportunity_id="opp-hidden",
            name="已失权商机",
            customer_name="已失权客户",
            owner=user,
            created_by=user,
        )
        visible_solution = Solution.objects.create(
            opportunity=visible_opportunity,
            name="可见方案",
            created_by=user,
            version_no=1,
            review_status="approved",
            is_current=True,
        )
        hidden_solution = Solution.objects.create(
            opportunity=hidden_opportunity,
            name="不可见方案",
            created_by=user,
            version_no=1,
            review_status="approved",
            is_current=True,
        )
        local_opportunity = Opportunity.objects.create(
            name="商城导入项目",
            customer_name="本地客户",
            owner=user,
            created_by=user,
        )
        local_solution = Solution.objects.create(
            opportunity=local_opportunity,
            name="商城导入方案",
            created_by=user,
            version_no=1,
            review_status="approved",
            is_current=True,
        )
        sync_opportunities.return_value = [visible_opportunity.id]

        listed = solutions(self.request("get", "/solutions", admin=False))
        self.assertEqual(
            {item["id"] for item in self.response_json(listed)["data"]},
            {visible_solution.id, local_solution.id},
        )

        hidden_detail = solutions(
            self.request("get", f"/solutions/{hidden_solution.id}", admin=False),
            solution_id=hidden_solution.id,
        )
        hidden_update = solutions(
            self.request("put", f"/solutions/{hidden_solution.id}", {"name": "越权修改"}, admin=False),
            solution_id=hidden_solution.id,
        )
        hidden_item = solution_items(self.request("post", "/solution-items", {
            "solution_id": hidden_solution.id,
            "quantity": 1,
        }, admin=False))
        hidden_export = export_solution(
            self.request("get", f"/exports/solutions/{hidden_solution.id}", admin=False),
            solution_id=hidden_solution.id,
        )

        for response in (hidden_detail, hidden_update, hidden_item, hidden_export):
            self.assertEqual(response.status_code, 404)
            self.assertEqual(self.response_json(response)["code"], "NOT_FOUND")

    @patch("maijie_mall_api.views_sales.sync_crm_opportunities")
    @patch("maijie_mall_api.views_sales.crm_sync_access_denied", return_value=True)
    def test_solution_list_uses_local_scope_after_crm_permission_denial(
        self, _access_denied, sync_opportunities,
    ):
        user = current_user(self.request("get", "/solutions", user_id="no-crm-user", admin=False))
        other = AppUser.objects.create(auth_user_id="other-user", name="其他用户")
        owned_opportunity = Opportunity.objects.create(
            source_opportunity_id="opp-owned",
            name="本人项目",
            customer_name="本人客户",
            owner=user,
            created_by=user,
        )
        other_opportunity = Opportunity.objects.create(
            source_opportunity_id="opp-other",
            name="他人项目",
            customer_name="他人客户",
            owner=other,
            created_by=other,
        )
        owned_solution = Solution.objects.create(
            opportunity=owned_opportunity,
            name="本人方案",
            created_by=user,
            version_no=1,
            review_status="approved",
            is_current=True,
        )
        Solution.objects.create(
            opportunity=other_opportunity,
            name="他人方案",
            created_by=other,
            version_no=1,
            review_status="approved",
            is_current=True,
        )

        response = solutions(self.request("get", "/solutions", user_id="no-crm-user", admin=False))

        self.assertEqual(
            [item["id"] for item in self.response_json(response)["data"]],
            [owned_solution.id],
        )
        sync_opportunities.assert_not_called()

    @patch("maijie_mall_api.views_sales.sync_crm_opportunities")
    def test_solution_detail_exposes_crm_source_and_history_lock_state(self, sync_opportunities):
        user = current_user(self.request("get", "/solutions"))
        opportunity = Opportunity.objects.create(
            source_opportunity_id="opp-history",
            name="历史商机",
            customer_name="历史客户",
            owner=user,
            created_by=user,
            presales_completed=True,
        )
        solution = Solution.objects.create(opportunity=opportunity, name="历史方案", created_by=user)
        sync_opportunities.return_value = [opportunity.id]

        response = solutions(
            self.request("get", f"/solutions/{solution.id}"),
            solution_id=solution.id,
        )
        data = self.response_json(response)["data"]

        self.assertEqual(response.status_code, 200)
        self.assertEqual(data["source_opportunity_id"], "opp-history")
        self.assertTrue(data["opportunity_presales_completed"])

    def test_presales_attachment_is_saved_in_app_media(self):
        from .api_utils import current_user

        actor = self.request("post", "/opportunities", {"name": "附件测试", "customer_name": "测试学校"})
        user = current_user(actor)
        opportunity = Opportunity.objects.create(
            name="附件测试", customer_name="测试学校", owner=user, created_by=user,
        )
        upload = SimpleUploadedFile("需求说明.pdf", b"%PDF-1.4\npreview", content_type="application/pdf")
        request = self.factory.post(
            f"/opportunities/{opportunity.id}/presales-attachments",
            {"file": upload, "note": "客户需求"},
        )
        request.auth_user_id = "u-001"
        request.auth_user_name = "用户u-001"
        request.auth_can_use_system_admin = True
        with tempfile.TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            response = opportunities(
                request,
                opportunity_id=opportunity.id,
                action="presales-attachments",
            )
            payload = self.response_json(response)["data"]
            relative_path = payload["url"].removeprefix("/maijie-mall-media/")
            self.assertEqual(response.status_code, 201)
            self.assertTrue((Path(media_root) / relative_path).is_file())

    def test_presales_reminder_materials_are_saved_and_returned_in_history(self):
        from .api_utils import current_user

        actor = self.request("post", "/opportunities", {"name": "催办测试", "customer_name": "测试学校"})
        user = current_user(actor)
        opportunity = Opportunity.objects.create(
            name="催办测试", customer_name="测试学校", owner=user, created_by=user,
        )
        create_file = SimpleUploadedFile("要求.pdf", b"%PDF-1.4\nrequest", content_type="application/pdf")
        create_request = self.factory.post(
            f"/opportunities/{opportunity.id}/presales-reminders/form",
            {
                "node_key": "presales_apply",
                "task_id": "1",
                "title": "补充资料",
                "assigned_to": str(user.id),
                "reminder_file": create_file,
            },
        )
        create_request.auth_user_id = "u-001"
        create_request.auth_user_name = "用户u-001"
        create_request.auth_can_use_system_admin = True

        with tempfile.TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            create_response = opportunities(
                create_request,
                opportunity_id=opportunity.id,
                action="presales-reminders-form",
            )
            reminder = self.response_json(create_response)["data"]
            create_material = reminder["history"][0]["reminder_material"]
            self.assertTrue((Path(media_root) / create_material["url"].removeprefix("/maijie-mall-media/")).is_file())

            complete_file = SimpleUploadedFile("结果.pdf", b"%PDF-1.4\nresult", content_type="application/pdf")
            complete_request = self.factory.post(
                f"/opportunities/{opportunity.id}/presales-reminders/{reminder['id']}/complete",
                {"completion_text": "资料已补齐", "completion_file": complete_file},
            )
            complete_request.auth_user_id = "u-001"
            complete_request.auth_user_name = "用户u-001"
            complete_request.auth_can_use_system_admin = True
            complete_response = opportunities(
                complete_request,
                opportunity_id=opportunity.id,
                action="presales-reminders",
                record_id=reminder["id"],
                sub_action="complete",
            )
            completed = self.response_json(complete_response)["data"]
            completion = completed["history"][-1]
            self.assertEqual(completed["status"], "done")
            self.assertEqual(completion["completion_text"], "资料已补齐")
            self.assertTrue((Path(media_root) / completion["completion_material"]["url"].removeprefix("/maijie-mall-media/")).is_file())

    @patch("maijie_mall_api.views_sales.sync_crm_opportunities")
    def test_presales_progress_returns_five_grouped_workflow_nodes(self, sync_opportunities):
        from .api_utils import current_user

        actor = self.request("post", "/opportunities", {"name": "进度测试", "customer_name": "测试学校"})
        user = current_user(actor)
        opportunity = Opportunity.objects.create(
            source_opportunity_id="opp-progress",
            name="进度测试", customer_name="测试学校", owner=user, created_by=user,
        )
        sync_opportunities.return_value = [opportunity.id]
        PresalesRecord.objects.create(
            opportunity=opportunity,
            kind="task",
            status="done",
            payload={"node_key": "presales_apply", "title": "提交售前申请"},
            created_by=user,
        )
        PresalesRecord.objects.create(
            opportunity=opportunity,
            kind="task",
            status="doing",
            payload={"node_key": "requirement_confirm", "title": "确认客户需求"},
            created_by=user,
        )

        response = opportunities(
            self.request("get", f"/opportunities/{opportunity.id}/presales-progress"),
            opportunity_id=opportunity.id,
            action="presales-progress",
        )
        data = self.response_json(response)["data"]

        self.assertEqual(response.status_code, 200)
        self.assertEqual(data["total_count"], 5)
        self.assertEqual(data["done_count"], 1)
        self.assertEqual(data["progress_percent"], 20)
        self.assertFalse(data["presales_completed"])
        self.assertEqual([node["key"] for node in data["nodes"]], [
            "presales_apply",
            "requirement_confirm",
            "solution_design",
            "quotation_review",
            "delivery_handover",
        ])
        self.assertEqual(data["nodes"][0]["tasks"][0]["title"], "提交售前申请")
        self.assertEqual(data["nodes"][0]["status"], "done")
        self.assertEqual(data["nodes"][1]["status"], "doing")

    def test_temp_product_can_be_approved_into_catalog(self):
        user_request = self.request("post", "/temp-products", self.review_ready_temp_payload("临时摄像机"))
        created = temp_products(user_request)
        temp_id = self.response_json(created)["data"]["id"]
        item = TempProduct.objects.get(pk=temp_id)
        temp_products(
            self.request("post", f"/temp-products/{temp_id}/conversion-request", {"note": "申请入库"}),
            product_id=temp_id,
            action="conversion-request",
        )
        approved = temp_products(
            self.request("post", f"/temp-products/{temp_id}/conversion-review/approve", {}),
            product_id=temp_id,
            action="conversion-approve",
        )
        self.assertEqual(approved.status_code, 201)
        item.refresh_from_db()
        self.assertTrue(item.converted)
        self.assertEqual(item.converted_product_archive_id, 91001)
        self.assertIsNone(item.converted_product_id)
        self.assertFalse(Product.objects.filter(name="临时摄像机").exists())
        conversion_request = item.conversion_requests.get()
        self.assertEqual(conversion_request.status, "approved")
        self.assertEqual(conversion_request.archive_product_id, 91001)
        self.assertEqual(conversion_request.idempotency_key, "mall-conversion-test-r1")

    def test_archive_failure_keeps_conversion_request_pending(self):
        created = temp_products(self.request(
            "post",
            "/temp-products",
            self.review_ready_temp_payload("档案创建失败商品"),
        ))
        temp_id = self.response_json(created)["data"]["id"]
        temp_products(
            self.request("post", f"/temp-products/{temp_id}/conversion-request", {}),
            product_id=temp_id,
            action="conversion-request",
        )
        self.product_archive_promotion_mock.side_effect = ProductArchivePromotionError(
            "金蝶代码已存在",
            status=409,
            code="KINGDEE_CODE_CONFLICT",
        )

        response = temp_products(
            self.request("post", f"/temp-products/{temp_id}/conversion-review/approve", {}),
            product_id=temp_id,
            action="conversion-approve",
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.response_json(response)["code"], "KINGDEE_CODE_CONFLICT")
        item = TempProduct.objects.get(id=temp_id)
        self.assertFalse(item.converted)
        self.assertEqual(item.conversion_status, "pending")
        self.assertEqual(item.conversion_requests.get().status, "pending")

    def test_temp_product_review_requires_pending_request(self):
        created = temp_products(self.request("post", "/temp-products", {"name": "未提交商品"}))
        temp_id = self.response_json(created)["data"]["id"]

        response = temp_products(
            self.request("post", f"/temp-products/{temp_id}/conversion-review/approve", {}),
            product_id=temp_id,
            action="conversion-approve",
        )

        self.assertEqual(response.status_code, 409)


class RoleAssignmentTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.config, _ = RoleAssignmentConfig.objects.update_or_create(
            key="default", defaults={"configured": True, "revision": 0},
        )
        self.admin_role = Role.objects.get(code="admin")
        self.salesperson_role = Role.objects.get(code="salesperson")

    def request(self, method, path, payload=None, *, admin=True, user_id="admin-user"):
        request_method = getattr(self.factory, method.lower())
        request = request_method(
            path,
            data=json.dumps(payload or {}) if method.lower() != "get" else payload or {},
            content_type="application/json" if method.lower() != "get" else None,
        )
        request.auth_user_id = user_id
        request.auth_user_name = user_id
        request.auth_can_use_system_admin = admin
        return request

    def user(self, user_id="employee-1", *, direct=None, ancestors=None, admin=False):
        return AppUser.objects.create(
            auth_user_id=user_id,
            name=user_id,
            can_use_system_admin=admin,
            department_ids=direct or [],
            department_ancestor_ids=ancestors or direct or [],
            org_synced_at=timezone.now(),
        )

    def rule(self, role, scope_type, target_id):
        return RoleAssignmentRule.objects.create(
            role=role,
            scope_type=scope_type,
            target_id=target_id,
            target_name=target_id,
        )

    def test_department_and_department_sub_rules_match_expected_users(self):
        direct_user = self.user("direct", direct=["child"], ancestors=["root", "child"])
        child_user = self.user("child", direct=["grandchild"], ancestors=["root", "child", "grandchild"])
        self.rule(self.salesperson_role, RoleAssignmentRule.SCOPE_DEPARTMENT, "child")
        self.assertIn("salesperson", effective_role_codes(direct_user))
        self.assertNotIn("salesperson", effective_role_codes(child_user))

        RoleAssignmentRule.objects.all().delete()
        self.rule(self.salesperson_role, RoleAssignmentRule.SCOPE_DEPARTMENT_WITH_SUB, "child")
        self.assertIn("salesperson", effective_role_codes(direct_user))
        self.assertIn("salesperson", effective_role_codes(child_user))

    def test_employee_rule_and_exclusion_override(self):
        user = self.user("employee-1", direct=["sales"], ancestors=["sales"])
        self.rule(self.salesperson_role, RoleAssignmentRule.SCOPE_EMPLOYEE, user.auth_user_id)
        self.assertIn("salesperson", effective_role_codes(user))

        self.rule(self.salesperson_role, RoleAssignmentRule.SCOPE_EXCLUDED_EMPLOYEE, user.auth_user_id)
        self.assertNotIn("salesperson", effective_role_codes(user))

    def test_configured_assignment_does_not_fall_back_to_legacy_m2m(self):
        user = self.user()
        user.roles.add(self.salesperson_role)
        self.assertNotIn("salesperson", effective_role_codes(user))

    def test_system_admin_always_has_admin_role(self):
        self.assertEqual(effective_role_codes(self.user(admin=True)), ["admin"])

    @patch("maijie_mall_api.views_admin.organization_snapshot")
    def test_save_succeeds_and_records_audit_log(self, snapshot_mock):
        snapshot_mock.return_value = (
            [{"deptId": "sales", "name": "销售部"}],
            [{"userId": "u1", "name": "张三"}],
            9,
        )
        response = role_assignments(self.request("put", "/roles/assignments", {
            "items": [{
                "roleCode": "salesperson",
                "scopeType": "department",
                "targetId": "sales",
            }],
            "revision": 0,
            "orgRevision": 9,
        }))

        self.assertEqual(response.status_code, 200)
        self.config.refresh_from_db()
        self.assertEqual(self.config.revision, 1)
        self.assertTrue(AuditLog.objects.filter(
            object_type="role_assignment",
            object_id=1,
            action="update",
        ).exists())

    @patch("maijie_mall_api.views_admin.organization_snapshot")
    def test_save_rejects_stale_org_revision(self, snapshot_mock):
        snapshot_mock.return_value = ([], [], 9)
        response = role_assignments(self.request("put", "/roles/assignments", {
            "items": [], "revision": 0, "orgRevision": 8,
        }))
        self.assertEqual(response.status_code, 409)
        self.assertEqual(json.loads(response.content)["code"], "ORG_REVISION_CONFLICT")

    @patch("maijie_mall_api.views_admin.organization_snapshot")
    def test_save_rejects_missing_targets_and_stale_config_revision(self, snapshot_mock):
        snapshot_mock.return_value = ([{"deptId": "sales", "name": "销售部"}], [{"userId": "u1", "name": "张三"}], 9)
        missing = role_assignments(self.request("put", "/roles/assignments", {
            "items": [{"roleCode": "salesperson", "scopeType": "department", "targetId": "missing"}],
            "revision": 0, "orgRevision": 9,
        }))
        self.assertEqual(missing.status_code, 422)

        self.config.revision = 3
        self.config.save(update_fields=["revision"])
        stale = role_assignments(self.request("put", "/roles/assignments", {
            "items": [], "revision": 2, "orgRevision": 9,
        }))
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(json.loads(stale.content)["code"], "REVISION_CONFLICT")

    def test_role_definitions_cannot_be_modified_online(self):
        response = roles(self.request("put", f"/roles/{self.salesperson_role.id}", {"name": "changed"}), role_id=self.salesperson_role.id)
        self.assertEqual(response.status_code, 405)
        self.assertEqual(json.loads(response.content)["code"], "ROLE_DEFINITION_FIXED")
