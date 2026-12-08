from decimal import Decimal
from io import BytesIO
from email.message import Message
from urllib.error import HTTPError
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone

from .models import Category, Product, TempProduct
from .product_source import (
    _fetch_catalog,
    _first_configured_price,
    _normalize_category_row,
    _normalize_row,
    _upsert_products,
    _start_background_product_sync,
    request_product_asset,
    request_product_detail,
    request_product_video,
    sync_product_catalog,
)
from .serializers import category_out, product_summary_out


class CategoryMediaLevelsSyncTests(TestCase):
    def setUp(self):
        names = ('测试产品域', '一级分类', '二级分类', '三级分类')
        self.entries = [{
            'id': depth, 'level': depth, 'sortOrder': depth,
            **dict(zip(('productDomain', 'levelTwo', 'levelThree', 'levelFour'), names[:depth])),
            'introductionVideos': [{'title': f'{depth} 层视频', 'body': f'{depth} 层正文', 'url': f'/media/{depth}.mp4'}],
            'introductionFiles': [{'name': f'{depth} 层介绍.pdf', 'url': f'/media/{depth}.pdf'}],
        } for depth in range(1, 5)]
        self.names = names

    def sync(self):
        def fetch(route):
            if route.startswith('products/'):
                return {'items': [], 'total': 0}
            self.assertTrue(route.startswith('categories/'))
            return {'items': self.entries, 'total': len(self.entries)}
        with patch('maijie_mall_api.product_source._request_json', side_effect=fetch):
            _upsert_products(*_fetch_catalog())

    def test_complete_directory_syncs_each_levels_own_video_and_files(self):
        self.sync()
        for depth, name in enumerate(self.names, 1):
            with self.subTest(depth=depth):
                item = category_out(Category.objects.get(name=name), nested=False)
                self.assertEqual(item['introduction_videos'], self.entries[depth - 1]['introductionVideos'])
                self.assertEqual(item['introduction_video_url'], f'/media/{depth}.mp4')
                self.assertEqual(item['introduction_files'], self.entries[depth - 1]['introductionFiles'])

    def test_missing_or_empty_media_clears_stale_links_without_inheriting_parent(self):
        self.sync()
        self.entries[0].pop('introductionVideos')
        self.entries[0].pop('introductionFiles')
        for entry in self.entries[2:]:
            entry['introductionVideos'] = []
            entry['introductionVideoUrl'] = '/legacy-must-not-reappear.mp4'
            entry['introductionFiles'] = []
        self.sync()
        for depth, name in enumerate(self.names, 1):
            with self.subTest(depth=depth):
                category = Category.objects.get(name=name)
                if depth == 2:
                    self.assertEqual(category.introduction_video_url, '/media/2.mp4')
                    self.assertEqual(category.introduction_files, self.entries[1]['introductionFiles'])
                else:
                    self.assertEqual(category.introduction_video_url, '')
                    self.assertEqual(category.introduction_videos, [])
                    self.assertEqual(category.introduction_files, [])


@override_settings(PRODUCT_ARCHIVE_CATALOG={
    "BASE_URL": "http://product-archive-backend:8000/api/internal/product-catalog/",
    "PRODUCTS_PATH": "products/",
    "TIMEOUT_SECONDS": 8,
    "SYNC_INTERVAL_SECONDS": 300,
})
class ProductSourceSyncTests(TestCase):
    def setUp(self):
        # These fixtures exercise the legacy inline taxonomy. The dedicated
        # four-level endpoint is covered by the four-level integration tests.
        directory = patch("maijie_mall_api.product_source._fetch_category_nodes", return_value=[])
        directory.start()
        self.addCleanup(directory.stop)

    def tearDown(self):
        cache.clear()
        super().tearDown()

    def test_third_category_introduction_comes_from_taxonomy_and_clears_on_sync(self):
        row = {
            "product_domain": "自制设备",
            "category_a": "自制设备",
            "category_b": "智能讲台系列",
            "category_c": "讲台产品",
            "category_a_sort_order": 10,
            "category_b_sort_order": 20,
            "category_c_sort_order": 30,
            "introductionVideoUrl": "/api/product-archive/category/3/video/",
            "introductionFiles": [
                {"name": "讲台介绍.pdf", "url": "/api/product-archive/category/3/file/"},
                {"name": "不安全文件", "url": "javascript:alert(1)"},
            ],
        }
        _upsert_products([], [row])
        category = Category.objects.get(name="讲台产品")
        self.assertEqual(category_out(category, nested=False)["introduction_video_url"], row["introductionVideoUrl"])
        self.assertEqual(category_out(category, nested=False)["introduction_videos"], [
            {"title": "系列介绍视频", "body": "", "url": row["introductionVideoUrl"]},
        ])
        self.assertEqual(category_out(category, nested=False)["introduction_files"], [row["introductionFiles"][0]])

        _upsert_products([], [{**row, "introductionVideoUrl": "", "introductionFiles": []}])
        category.refresh_from_db()
        self.assertEqual(category.introduction_video_url, "")
        self.assertEqual(category.introduction_videos, [])
        self.assertEqual(category.introduction_files, [])

    def test_category_video_playlist_preserves_text_and_order_and_clears_old_media(self):
        row = {
            "product_domain": "自制设备", "category_a": "自制设备",
            "category_b": "智能讲台系列", "category_c": "讲台产品",
            "category_a_sort_order": 10, "category_b_sort_order": 20, "category_c_sort_order": 30,
            "introductionVideoUrl": "/legacy.mp4",
            "introductionVideos": [
                {"title": " 系列概览 ", "body": "产品概览\n适用场景", "url": "/videos/2.mp4"},
                {"title": "无效链接", "url": "javascript:alert(1)"},
                {"title": "产品操作", "body": "<b>原文</b>", "url": "https://example.test/videos/1.webm"},
                {"url": "//unsafe.test/video.mp4"},
                {"url": "https://user:password@example.test/video.mp4"},
                None,
            ],
        }
        _upsert_products([], [_normalize_category_row(row)])
        category = Category.objects.get(name="讲台产品")
        self.assertEqual(category_out(category, nested=False)["introduction_videos"], [
            {"title": "系列概览", "body": "产品概览\n适用场景", "url": "/videos/2.mp4"},
            {"title": "产品操作", "body": "<b>原文</b>", "url": "https://example.test/videos/1.webm"},
        ])
        self.assertEqual(category.introduction_video_url, "/videos/2.mp4")

        # Empty lists override legacy URLs, so removed videos cannot reappear.
        _upsert_products([], [{**row, "introductionVideos": []}])
        category.refresh_from_db()
        self.assertEqual(category.introduction_videos, [])
        self.assertEqual(category.introduction_video_url, "")

        _upsert_products([], [row])
        _upsert_products([], [{key: value for key, value in row.items()
                              if key not in {"introductionVideos", "introductionVideoUrl"}}])
        category.refresh_from_db()
        self.assertEqual(category.introduction_videos, [])
        self.assertEqual(category.introduction_video_url, "")

    def test_product_rows_do_not_supply_category_introduction(self):
        row = {
            "product_domain": "自制设备", "category_a": "自制设备",
            "category_b": "智能讲台系列", "category_c": "讲台产品",
            "category_a_sort_order": 10, "category_b_sort_order": 20, "category_c_sort_order": 30,
        }
        product = _normalize_row({
            "id": 912, "product_domain": row["product_domain"],
            "category_a": row["category_b"], "category_b": row["category_c"],
            "introductionVideoUrl": "/unrelated-product-video.mp4",
        })
        _upsert_products([product], [row])
        self.assertEqual(Category.objects.get(name="讲台产品").introduction_video_url, "")

    @patch("maijie_mall_api.product_source.Thread")
    @patch("maijie_mall_api.product_source.cache.add")
    def test_forced_background_sync_bypasses_stale_distributed_lock(self, cache_add, thread):
        started = _start_background_product_sync(force=True)

        self.assertTrue(started)
        cache_add.assert_not_called()
        thread.return_value.start.assert_called_once_with()

    @patch("maijie_mall_api.product_source._start_background_product_sync", return_value=True)
    def test_forced_background_sync_starts_even_when_snapshot_is_recent(self, start_sync):
        Product.objects.create(
            product_archive_id=901,
            name="已有商品",
            sku="ARCHIVE-901",
            category=self._category(),
            status="active",
            archive_synced_at=timezone.now(),
        )

        result, syncing = sync_product_catalog(force=True, background=True)

        self.assertTrue(result["in_progress"])
        self.assertTrue(syncing)
        start_sync.assert_called_once_with(force=True)

    def test_normalize_row_preserves_product_archive_category_names(self):
        row = _normalize_row({
            "id": 1,
            "product_domain": " 自制设备 ",
            "category_a": "智能讲台系列",
            "category_b": "讲台产品",
            "product_domain_sort_order": 10,
            "category_a_sort_order": 20,
            "category_b_sort_order": 30,
        })

        self.assertEqual(row["category_a"], "自制设备")
        self.assertEqual(row["category_b"], "智能讲台系列")
        self.assertEqual(row["category_c"], "讲台产品")
        self.assertEqual(row["category_a_sort_order"], 10)
        self.assertEqual(row["category_b_sort_order"], 20)
        self.assertEqual(row["category_c_sort_order"], 30)

    def test_normalize_taxonomy_row_maps_each_level_sort_order(self):
        row = _normalize_category_row({
            "product_domain": "合作设备",
            "category_a": "合作设备",
            "category_b": "会议室硬件产品",
            "category_c": "无线会议发言单元",
            "product_domain_sort_order": 30,
            "category_a_sort_order": 30,
            "category_b_sort_order": 10,
            "category_c_sort_order": 10,
        })

        self.assertEqual(row["category_a_sort_order"], 30)
        self.assertEqual(row["category_b_sort_order"], 30)
        self.assertEqual(row["category_c_sort_order"], 10)

    def test_normalize_row_preserves_product_service_fees(self):
        row = _normalize_row({
            "id": 2,
            "hasInstallationFee": "是",
            "installationFee": "88.129",
            "hasDebuggingFee": True,
            "debuggingFee": "12.30",
        })

        self.assertTrue(row["has_installation_fee"])
        self.assertEqual(row["installation_fee"], Decimal("88.13"))
        self.assertTrue(row["has_debugging_fee"])
        self.assertEqual(row["debugging_fee"], Decimal("12.30"))

    def test_normalize_row_preserves_the_complete_price_chain(self):
        row = _normalize_row({
            "id": 5,
            "unit_price": "8000.00",
            "salesperson_price": "9200.50",
            "distributor_price": "10500.00",
            "budget_price": "11000.00",
            "market_reference_price": "12000.00",
        })

        self.assertEqual(row["unit_price"], Decimal("8000.00"))
        self.assertEqual(row["salesperson_price"], Decimal("9200.50"))
        self.assertEqual(row["distributor_price"], Decimal("10500.00"))
        self.assertEqual(row["budget_price"], Decimal("11000.00"))
        self.assertEqual(row["market_reference_price"], Decimal("12000.00"))

    def test_guide_price_fallback_prefers_market_reference_and_preserves_zero(self):
        self.assertEqual(
            _first_configured_price(None, None, None, Decimal("9200.50"), Decimal("8000.00")),
            Decimal("9200.50"),
        )
        self.assertEqual(
            _first_configured_price(Decimal("0"), Decimal("10500.00"), Decimal("9200.50")),
            Decimal("0"),
        )

    def test_normalize_row_preserves_member_product_attribute_in_commodity_snapshot(self):
        row = _normalize_row({
            "id": 3,
            "productAttribute": "流量产品",
            "commodity": {
                "id": 21,
                "commodityAttribute": "明星商品",
                "commodityAttributeColor": "#DC2626",
                "commodityAttributeTextColor": "#DC2626",
                "commodityAttributeBackgroundColor": "#FEE2E2",
            },
        })

        self.assertEqual(row["product_attribute"], "流量产品")
        self.assertEqual(row["commodity"]["productAttribute"], "流量产品")
        self.assertEqual(row["commodity"]["commodityAttribute"], "明星商品")
        self.assertEqual(row["commodity"]["commodityAttributeColor"], "#DC2626")
        self.assertEqual(row["commodity"]["commodityAttributeTextColor"], "#DC2626")
        self.assertEqual(row["commodity"]["commodityAttributeBackgroundColor"], "#FEE2E2")

    def test_normalize_row_treats_unknown_product_attribute_as_normal(self):
        row = _normalize_row({"id": 4, "productAttribute": "未知属性", "commodity": {"id": 22}})

        self.assertEqual(row["product_attribute"], "普通产品")
        self.assertEqual(row["commodity"]["productAttribute"], "普通产品")

    def test_product_summary_exposes_member_product_attribute(self):
        product = Product.objects.create(
            name="产品款式",
            category=self._category(),
            lifecycle="待开发",
            commodity_info={"id": 23, "productAttribute": "明星产品"},
        )

        summary = product_summary_out(product)
        self.assertEqual(summary["product_attribute"], "明星产品")
        self.assertEqual(summary["lifecycle"], "待开发")

    @patch("maijie_mall_api.product_source._request_json")
    def test_product_detail_uses_internal_catalog_cache_and_rewrites_resources(self, request_json):
        request_json.return_value = {
            "ok": True,
            "item": {
                "id": 42,
                "revision": "2026-09-11T05:00:00+00:00",
                "imageThumb": "/api/product-archive/products/42/image/?slot=cover&variant=thumbnail",
                "imagePreview": "/api/product-archive/products/42/image/?slot=cover&variant=preview",
                "documentUrls": {
                    "manual": "/files/product_archive/product_documents/manual.pdf?token=expired",
                    "video": "https://example.com/video",
                },
                "optionalGroups": [{
                    "items": [{
                        "productId": 43,
                        "imageThumb": "/api/product-archive/products/43/image/?slot=cover&variant=thumbnail",
                    }],
                }],
                "introductionVideo": {"fileName": "介绍.mp4", "fileType": "video/mp4", "size": 4096},
            },
        }

        first = request_product_detail(42, cache_version="revision-1")
        second = request_product_detail(42, cache_version="revision-1")

        self.assertEqual(request_json.call_count, 1)
        self.assertEqual(
            first["imageThumb"],
            "/api/maijie-mall/product-archive-products/42/image?slot=cover&variant=thumbnail&revision=2026-09-11T05%3A00%3A00%2B00%3A00&image_quality=detail-v2",
        )
        self.assertEqual(
            first["imagePreview"],
            "/api/maijie-mall/product-archive-products/42/image?slot=cover&variant=preview&revision=2026-09-11T05%3A00%3A00%2B00%3A00&image_quality=detail-v2",
        )
        self.assertEqual(
            first["documentUrls"]["manual"],
            "/api/maijie-mall/product-archive-products/42/asset?path=product_documents%2Fmanual.pdf",
        )
        self.assertEqual(first["documentUrls"]["video"], "https://example.com/video")
        self.assertEqual(first["introductionVideoUrl"], "/api/maijie-mall/product-archive-products/42/video")
        self.assertEqual(
            first["optionalGroups"][0]["items"][0]["imageThumb"],
            "/api/maijie-mall/product-archive-products/43/image?slot=cover&variant=thumbnail&revision=2026-09-11T05%3A00%3A00%2B00%3A00&image_quality=detail-v2",
        )
        self.assertEqual(second, first)

        request_json.return_value["item"]["name"] = "刷新后的产品"
        refreshed = request_product_detail(42, cache_version="revision-1", force_refresh=True)
        self.assertEqual(request_json.call_count, 2)
        self.assertEqual(refreshed["name"], "刷新后的产品")

    @patch("maijie_mall_api.product_source._request_json")
    def test_missing_or_removed_product_video_has_no_playback_url(self, request_json):
        request_json.return_value = {"ok": True, "item": {"id": 42, "introductionVideo": None}}
        self.assertEqual(request_product_detail(42, cache_version="no-video")["introductionVideoUrl"], "")
        request_json.return_value["item"]["introductionVideo"] = {"fileType": "video/webm"}
        self.assertEqual(request_product_detail(42, cache_version="no-video", force_refresh=True)["introductionVideoUrl"],
                         "/api/maijie-mall/product-archive-products/42/video")
        request_json.return_value["item"]["introductionVideo"] = None
        self.assertEqual(request_product_detail(42, cache_version="no-video", force_refresh=True)["introductionVideoUrl"], "")

    @override_settings(AUTH_SERVICE_INTROSPECTION_SECRET="test-service-secret")
    @patch("maijie_mall_api.product_source.urllib.request.urlopen")
    def test_product_video_stream_forwards_range_and_service_identity(self, urlopen):
        class VideoResponse(BytesIO):
            status = 206
            headers = {
                "Content-Type": "video/mp4", "Content-Length": "4", "Content-Range": "bytes 3-6/10",
            }

        urlopen.return_value = VideoResponse(b"3456")
        result = request_product_video(42, range_header="bytes=3-6")
        self.assertEqual(result["status"], 206)
        self.assertEqual(result["response"].read(), b"3456")
        result["response"].close()
        internal_request = urlopen.call_args.args[0]
        self.assertIn("products/42/video/", internal_request.full_url)
        self.assertEqual(internal_request.get_header("Range"), "bytes=3-6")
        self.assertEqual(internal_request.get_header("X-internal-service"), "maijie-mall-backend")

    @override_settings(AUTH_SERVICE_INTROSPECTION_SECRET="test-service-secret")
    @patch("maijie_mall_api.product_source.urllib.request.urlopen")
    def test_product_video_missing_or_unsatisfiable_range_preserves_status(self, urlopen):
        headers = Message()
        headers["Content-Range"] = "bytes */10"
        urlopen.side_effect = HTTPError("http://archive.test/video", 416, "range", headers, BytesIO(b""))
        result = request_product_video(42, range_header="bytes=999-")
        self.assertEqual(result["status"], 416)
        self.assertEqual(result["content_range"], "bytes */10")
        result["response"].close()
        urlopen.side_effect = HTTPError("http://archive.test/video", 404, "missing", Message(), BytesIO(b""))
        result = request_product_video(42)
        self.assertEqual(result["status"], 404)
        result["response"].close()

    @override_settings(AUTH_SERVICE_INTROSPECTION_SECRET="test-service-secret")
    @patch("maijie_mall_api.product_source.urllib.request.urlopen")
    def test_product_asset_returns_upstream_without_buffering(self, urlopen):
        class AssetResponse(BytesIO):
            headers = {
                "Content-Type": "application/pdf",
                "Content-Length": "13",
                "Content-Disposition": 'inline; filename="manual.pdf"',
                "Cache-Control": "private, max-age=300",
            }

            def __init__(self, value):
                super().__init__(value)
                self.read_called = False

            def read(self, *args, **kwargs):
                self.read_called = True
                return super().read(*args, **kwargs)

        upstream = AssetResponse(b"%PDF-1.4\nmall")
        urlopen.return_value = upstream

        result = request_product_asset(42, "product_documents/manual.pdf")

        self.assertIs(result["response"], upstream)
        self.assertFalse(upstream.read_called)
        self.assertEqual(result["content_type"], "application/pdf")
        result["response"].close()

    @patch("maijie_mall_api.product_source._request_json")
    def test_sync_applies_product_archive_category_tree_order(self, request_json):
        root_names = ["自制设备", "合作设备", "自制家具", "合作家具", "配套工程", "配套线材"]
        for index, name in enumerate(root_names):
            Category.objects.create(name=name, sort_order=600 - index)
        source_rows = []
        source_id = 1
        for root_index, name in reversed(list(enumerate(root_names, start=1))):
            if name == "自制设备":
                continue
            source_rows.append({
                "id": source_id,
                "label": f"{name}产品",
                "product_domain": name,
                "category_a": "通用系列",
                "category_b": "通用产品",
                "product_domain_sort_order": root_index * 10,
                "category_a_sort_order": 10,
                "category_b_sort_order": 10,
                "is_active": True,
            })
            source_id += 1
        source_rows.extend([
            {
                "id": source_id,
                "label": "录播产品",
                "product_domain": "自制设备",
                "category_a": "智能录播系列",
                "category_b": "常态化录播产品",
                "product_domain_sort_order": 10,
                "category_a_sort_order": 30,
                "category_b_sort_order": 10,
                "is_active": True,
            },
            {
                "id": source_id + 1,
                "label": "演讲台",
                "product_domain": "自制设备",
                "category_a": "智能讲台系列",
                "category_b": "演讲台产品",
                "product_domain_sort_order": 10,
                "category_a_sort_order": 10,
                "category_b_sort_order": 20,
                "is_active": True,
            },
            {
                "id": source_id + 2,
                "label": "讲台",
                "product_domain": "自制设备",
                "category_a": "智能讲台系列",
                "category_b": "讲台产品",
                "product_domain_sort_order": 10,
                "category_a_sort_order": 10,
                "category_b_sort_order": 10,
                "is_active": True,
            },
            {
                "id": source_id + 3,
                "label": "板书产品",
                "product_domain": "自制设备",
                "category_a": "教室板书系列",
                "category_b": "单书写板产品",
                "product_domain_sort_order": 10,
                "category_a_sort_order": 20,
                "category_b_sort_order": 10,
                "is_active": True,
            },
        ])
        request_json.return_value = {
            "ok": True,
            "items": source_rows,
            "total": len(source_rows),
        }

        sync_product_catalog(force=True)

        self.assertEqual(
            list(
                Category.objects.filter(parent__isnull=True, name__in=root_names)
                .order_by("sort_order", "id")
                .values_list("name", flat=True)
            ),
            root_names,
        )
        own_device = Category.objects.get(parent__isnull=True, name="自制设备")
        self.assertEqual(
            list(own_device.children.filter(status="active").order_by("sort_order", "id").values_list("name", flat=True)),
            ["智能讲台系列", "教室板书系列", "智能录播系列"],
        )
        podium = own_device.children.get(name="智能讲台系列")
        self.assertEqual(
            list(podium.children.filter(status="active").order_by("sort_order", "id").values_list("name", flat=True)),
            ["讲台产品", "演讲台产品"],
        )

        # The product domain keeps its mall-owned position, while archive
        # second- and third-level nodes always return to archive order.
        own_device.display_order = Decimal("999.000000")
        own_device.save(update_fields=["display_order"])
        podium.display_order = Decimal("999.000000")
        podium.save(update_fields=["display_order"])
        podium_product = podium.children.get(name="讲台产品")
        podium_product.display_order = Decimal("999.000000")
        podium_product.save(update_fields=["display_order"])
        sync_product_catalog(force=True)
        own_device.refresh_from_db()
        podium.refresh_from_db()
        podium_product.refresh_from_db()
        self.assertEqual(own_device.display_order, Decimal("999.000000"))
        self.assertEqual(podium.display_order, Decimal("10.000000"))
        self.assertEqual(podium_product.display_order, Decimal("10.000000"))

    @patch("maijie_mall_api.product_source._request_json")
    def test_sync_restores_second_and_third_display_order_from_taxonomy(self, request_json):
        request_json.return_value = {
            "ok": True,
            "items": [],
            "categories": [
                {
                    "product_domain": "合作设备", "category_a": "合作设备",
                    "category_b": "第一二级", "category_c": "第一二级",
                    "product_domain_sort_order": 30, "category_a_sort_order": 10,
                    "category_b_sort_order": 10, "category_c_sort_order": 10,
                },
                {
                    "product_domain": "合作设备", "category_a": "合作设备",
                    "category_b": "第一二级", "category_c": "第一三级",
                    "product_domain_sort_order": 30, "category_a_sort_order": 10,
                    "category_b_sort_order": 10, "category_c_sort_order": 10,
                },
                {
                    "product_domain": "合作设备", "category_a": "合作设备",
                    "category_b": "第二二级", "category_c": "第二二级",
                    "product_domain_sort_order": 30, "category_a_sort_order": 20,
                    "category_b_sort_order": 20, "category_c_sort_order": 20,
                },
                {
                    "product_domain": "合作设备", "category_a": "合作设备",
                    "category_b": "第二二级", "category_c": "第二三级",
                    "product_domain_sort_order": 30, "category_a_sort_order": 20,
                    "category_b_sort_order": 10, "category_c_sort_order": 10,
                },
            ],
            "total": 0,
        }
        sync_product_catalog(force=True)
        root = Category.objects.get(parent__isnull=True, name="合作设备")
        first = root.children.get(name="第一二级")
        second = root.children.get(name="第二二级")
        first_third = first.children.get(name="第一三级")
        second_third = second.children.get(name="第二三级")
        first.display_order = Decimal("90")
        second.display_order = Decimal("5")
        first_third.display_order = Decimal("80")
        second_third.display_order = Decimal("2")
        Category.objects.bulk_update(
            [first, second, first_third, second_third], fields=["display_order"],
        )

        sync_product_catalog(force=True)

        self.assertEqual(
            list(root.children.order_by("display_order", "id").values_list("name", flat=True)),
            ["第一二级", "第二二级"],
        )
        first.refresh_from_db()
        second.refresh_from_db()
        first_third.refresh_from_db()
        second_third.refresh_from_db()
        self.assertEqual(first.display_order, Decimal("10.000000"))
        self.assertEqual(second.display_order, Decimal("20.000000"))
        self.assertEqual(second.source_sort_order, 20)
        self.assertEqual(first_third.display_order, Decimal("10.000000"))
        self.assertEqual(second_third.display_order, Decimal("10.000000"))

    @patch("maijie_mall_api.product_source._request_json")
    def test_sync_creates_active_mall_product_from_product_archive(self, request_json):
        legacy_root = Category.objects.create(name="显示设备", source_origin="legacy")
        legacy_child = Category.objects.create(name="智慧黑板", parent=legacy_root, source_origin="legacy")
        request_json.return_value = {
            "ok": True,
            "items": [{
                "id": 17,
                "label": "智慧黑板",
                "abbr": "黑板",
                "product_brand": "迈杰",
                "product_model": "MJ-HB-17",
                "product_domain": "自制设备",
                "category_a": "显示设备",
                "category_b": "智慧黑板",
                "plan_para": "支持多媒体教学",
                "parameterPreviewRows": [{
                    "id": "DEVICE-17-P1",
                    "scheme": "支持多媒体教学",
                    "tender": "招标要求支持多媒体教学",
                    "bid": "投标响应支持多媒体教学",
                }],
                "spec_text": "86 英寸",
                "quantity_unit": "台",
                "unit_price": "8000.00",
                "salesperson_price": "9200.00",
                "distributor_price": "10500.00",
                "budget_price": "11200.00",
                "market_reference_price": "12000.00",
                "comments": "标准教学配置",
                "kingdeeCode": "KD-HB-17",
                "lifecycle": "成熟产品",
                "package_info": "木箱",
                "config_info": "标准教学配置",
                "hasInstallationFee": True,
                "installationFee": "88.50",
                "hasDebuggingFee": True,
                "debuggingFee": "12.00",
                "is_active": True,
                "has_image": True,
                "archive_updated_at": "2026-07-28T08:00:00+00:00",
            }],
            "total": 1,
            "page": 1,
            "pageSize": 200,
        }

        result = sync_product_catalog(force=True)

        self.assertEqual(result["active_count"], 1)
        product = Product.objects.get(product_archive_id=17)
        self.assertEqual(product.name, "黑板")
        self.assertEqual(product.full_name, "智慧黑板")
        self.assertEqual(product.kingdee_code, "KD-HB-17")
        self.assertEqual(product.lifecycle, "成熟产品")
        self.assertEqual(product.packaging_method, "木箱")
        self.assertEqual(product.configuration_info, "标准教学配置")
        self.assertTrue(product.has_installation_fee)
        self.assertEqual(product.installation_fee, Decimal("88.50"))
        self.assertTrue(product.has_debugging_fee)
        self.assertEqual(product.debugging_fee, Decimal("12.00"))
        self.assertEqual(product.archive_parameters, [{
            "id": "DEVICE-17-P1",
            "scheme": "支持多媒体教学",
            "tender": "招标要求支持多媒体教学",
            "bid": "投标响应支持多媒体教学",
        }])
        self.assertEqual(product.sku, "KD-HB-17")
        self.assertEqual(product.guide_price, 12000)
        self.assertEqual(product.cost_price, 8000)
        self.assertEqual(product.a1_price, 8000)
        self.assertEqual(product.salesperson_price, 9200)
        self.assertEqual(product.dealer_price, 10500)
        self.assertEqual(product.budget_price, 11200)
        self.assertEqual(product.market_reference_price, 12000)
        self.assertEqual(product.status, "active")
        summary = product_summary_out(product)
        self.assertEqual(summary["salesperson_price"], 9200.0)
        self.assertEqual(summary["dealer_price"], 10500.0)
        self.assertEqual(summary["budget_price"], 11200.0)
        self.assertEqual(summary["market_reference_price"], 12000.0)
        self.assertEqual(product.category.name, "智慧黑板")
        self.assertEqual(product.category.parent.name, "显示设备")
        self.assertEqual(product.category.parent.parent.name, "自制设备")
        self.assertEqual(product.mall_catalog.code, "own_multimedia")
        self.assertEqual(product.media.get(type="image").url, "/api/maijie-mall/product-archive-products/17/image")
        legacy_root.refresh_from_db()
        legacy_child.refresh_from_db()
        self.assertEqual(legacy_root.status, "inactive")
        self.assertEqual(legacy_child.status, "inactive")

    @patch("maijie_mall_api.product_source._request_json")
    def test_sync_preserves_mall_disabled_category(self, request_json):
        root = Category.objects.create(
            name="自制设备",
            source_origin="product_archive",
            status="inactive",
            mall_status_override="inactive",
            sort_order=10,
            source_sort_order=10,
            display_order=10,
        )
        request_json.return_value = {
            "ok": True,
            "items": [{
                "id": 19,
                "label": "测试设备",
                "product_domain": "自制设备",
                "category_a": "测试系列",
                "category_b": "测试产品",
                "product_domain_sort_order": 10,
                "category_a_sort_order": 10,
                "category_b_sort_order": 10,
                "is_active": True,
            }],
            "total": 1,
        }

        sync_product_catalog(force=True)

        root.refresh_from_db()
        self.assertEqual(root.status, "inactive")
        self.assertEqual(root.mall_status_override, "inactive")

    @patch("maijie_mall_api.product_source._request_json")
    def test_sync_marks_missing_source_product_inactive(self, request_json):
        product = Product.objects.create(
            product_archive_id=22,
            kingdee_code="DEVICE-22",
            sku="DEVICE-22",
            name="旧设备",
            category=self._category(),
            status="active",
        )
        request_json.return_value = {"ok": True, "items": [], "total": 0, "page": 1, "pageSize": 200}

        sync_product_catalog(force=True)

        product.refresh_from_db()
        self.assertEqual(product.status, "inactive")

    @patch("maijie_mall_api.product_source._request_json")
    def test_sync_creates_empty_archive_domains_from_taxonomy(self, request_json):
        request_json.return_value = {
            "ok": True,
            "items": [],
            "categories": [
                {
                    "product_domain": "自有软件",
                    "category_a": "自有软件",
                    "category_b": "自有软件",
                    "category_c": "自有软件",
                    "category_a_sort_order": 70,
                    "category_b_sort_order": 70,
                    "category_c_sort_order": 70,
                },
                {
                    "product_domain": "服务产品",
                    "category_a": "服务产品",
                    "category_b": "服务产品",
                    "category_c": "服务产品",
                    "category_a_sort_order": 80,
                    "category_b_sort_order": 80,
                    "category_c_sort_order": 80,
                },
            ],
            "total": 0,
        }

        sync_product_catalog(force=True)

        self.assertEqual(
            list(
                Category.objects.filter(
                    parent__isnull=True,
                    status="active",
                    source_origin="product_archive",
                )
                .order_by("sort_order", "id")
                .values_list("name", flat=True)
            ),
            ["自有软件", "服务产品"],
        )

    @patch("maijie_mall_api.product_source._request_json")
    def test_sync_hides_stale_taxonomy_and_preserves_local_category_branch(self, request_json):
        stale_root = Category.objects.create(name="装修", source_origin="legacy")
        stale_second = Category.objects.create(name="旧工程", parent=stale_root, source_origin="legacy")
        current_root = Category.objects.create(name="自制设备", status="inactive")
        current_second = Category.objects.create(name="智能讲台系列", parent=current_root, status="inactive")
        current_third = Category.objects.create(name="讲台产品", parent=current_second, status="inactive")
        stale_series = Category.objects.create(name="旧讲台阵营", parent=current_root, source_origin="legacy")
        local_root = Category.objects.create(name="商城转正分类")
        local_child = Category.objects.create(name="本地商品分类", parent=local_root)
        Product.objects.create(name="商城转正商品", category=local_child, product_archive_id=None)
        TempProduct.objects.create(name="待转正商品", target_category=local_child)
        request_json.return_value = {
            "ok": True,
            "items": [{
                "id": 18,
                "label": "智慧讲台",
                "product_domain": "自制设备",
                "category_a": "智能讲台系列",
                "category_b": "讲台产品",
                "is_active": True,
            }],
            "total": 1,
        }

        sync_product_catalog(force=True)

        for category in (stale_root, stale_second, stale_series):
            category.refresh_from_db()
            self.assertEqual(category.status, "inactive")
        for category in (current_root, current_second, current_third, local_root, local_child):
            category.refresh_from_db()
            self.assertEqual(category.status, "active")

    @staticmethod
    def _category():
        from .models import Category

        return Category.objects.create(name="测试分类")
