from ._test_response import close_test_response
from io import BytesIO
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlsplit

from django.test import RequestFactory, TestCase, override_settings
from PIL import Image

from .models import Category, Product
from .image_quality import PRODUCT_IMAGE_CACHE_VERSION, PRODUCT_IMAGE_DERIVATIVES, product_image_derivatives
from .product_source import ProductSourceError, request_product_image
from .serializers import listing_image_url, preview_image_url
from .views_catalog import product_archive_image


class ProductImageQualityTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.product = Product.objects.create(
            name="高清图片产品", category=Category.objects.create(name="设备"), product_archive_id=123,
        )

    def request(self, method="get", **query):
        request = getattr(self.factory, method)("/product-archive-products/123/image", query)
        request.auth_user_id = "image-user"
        request.auth_user_name = "图片查看者"
        request.auth_actor_user_id = ""
        request.auth_actor_name = ""
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = False
        return request

    def test_previews_remove_thumbnail_limit_but_keep_slot_and_revision(self):
        url = "/api/maijie-mall/product-archive-products/123/image?slot=detail-2&width=480&variant=thumbnail&original=1"
        preview = parse_qs(urlsplit(preview_image_url(url, "revision-2")).query)
        self.assertNotIn("width", preview)
        self.assertNotIn("original", preview)
        self.assertEqual(preview["slot"], ["detail-2"])
        self.assertEqual(preview["revision"], ["revision-2"])
        self.assertEqual(preview["variant"], ["preview"])
        listing = parse_qs(urlsplit(listing_image_url(url)).query)
        self.assertEqual(listing["width"], ["480"])
        self.assertEqual(listing["image_quality"], [PRODUCT_IMAGE_CACHE_VERSION])
        self.assertEqual(preview_image_url("/local/image.png"), "/local/image.png")

    @patch("maijie_mall_api.product_source._request_headers", return_value={})
    @patch("maijie_mall_api.product_source.urllib.request.urlopen")
    def test_original_uses_dedicated_endpoint_and_original_size_limit(self, urlopen, _headers):
        response = MagicMock()
        response.headers = {"Content-Type": "image/png"}
        response.read.return_value = b"x" * (1024 * 1024 + 1)
        urlopen.return_value.__enter__.return_value = response
        result = request_product_image(123, variant="original", slot="detail-2")
        request_url = urlopen.call_args.args[0].full_url
        self.assertTrue(urlsplit(request_url).path.endswith("/products/123/image-original/"))
        self.assertEqual(parse_qs(urlsplit(request_url).query), {"slot": ["detail-2"]})
        self.assertEqual(result["body"], response.read.return_value)
        response.headers["Content-Length"] = str(31 * 1024 * 1024)
        with self.assertRaises(ProductSourceError):
            request_product_image(123, variant="original")

    @patch("maijie_mall_api.views_catalog.request_product_image")
    def test_detail_and_zoom_share_bounded_original_derivatives_and_cache(self, read_image):
        output = BytesIO()
        Image.new("RGB", (1280, 720), "white").save(output, "JPEG")
        thumbnail = output.getvalue()
        output = BytesIO()
        Image.new("RGB", (3200, 1800), "white").save(output, "PNG")
        original = output.getvalue()

        def source(_product_id, *, variant, method="GET", slot="cover"):
            self.assertIn(variant, {"thumbnail", "original"})
            data = thumbnail if variant == "thumbnail" else original
            return {"body": b"" if method == "HEAD" else data,
                    "content_type": "image/jpeg", "content_length": str(len(data))}

        read_image.side_effect = source
        with TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            card = product_archive_image(self.request(width=480), 123)
            thumb = product_archive_image(self.request(variant="thumbnail"), 123)
            detail = product_archive_image(self.request(variant="detail"), 123)
            zoom = product_archive_image(self.request(variant="preview"), 123)
            # Even an older browser asking for an original receives the bounded preview.
            legacy_zoom = product_archive_image(self.request(original="1"), 123)
            self.assertEqual(thumb.content, thumbnail)
            self.assertEqual(legacy_zoom.content, zoom.content)
            for response, variant in ((detail, "detail"), (zoom, "preview")):
                edge, max_bytes = PRODUCT_IMAGE_DERIVATIVES[variant]
                with Image.open(BytesIO(response.content)) as image:
                    self.assertEqual(image.size, (edge, edge * 9 // 16))
                self.assertLessEqual(len(response.content), max_bytes)
            head = product_archive_image(self.request("head", variant="preview"), 123)
            self.assertEqual(head["Content-Length"], str(len(zoom.content)))
            self.assertEqual(head.content, b"")
            with Image.open(BytesIO(card.content)) as image:
                self.assertEqual(image.size, (480, 270))
            cached = product_archive_image(self.request(variant="detail"), 123)
            self.assertEqual(cached.content, detail.content)
            self.assertEqual(read_image.call_count, 3)
            product_archive_image(self.request(variant="detail", revision="new-revision"), 123)
            product_archive_image(self.request(variant="preview", slot="detail-1"), 123)
            self.assertEqual(read_image.call_count, 5)

    @patch("maijie_mall_api.views_catalog.request_product_image")
    def test_uncached_head_does_not_download_or_decode_original(self, read_image):
        with TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            response = product_archive_image(self.request("head", variant="detail"), 123)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"")
        self.assertNotIn("Content-Length", response)
        read_image.assert_not_called()

    @patch("maijie_mall_api.views_catalog.request_product_image")
    def test_zoom_original_is_byte_exact_streamed_and_cached_without_decoding(self, read_image):
        output = BytesIO()
        Image.new("RGBA", (3200, 1800), (20, 80, 170, 120)).save(output, "PNG")
        original = output.getvalue()
        read_image.return_value = {
            "body": original, "content_type": "image/png", "content_length": str(len(original)),
        }
        with TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            with patch("maijie_mall_api.views_catalog.Image.open", side_effect=AssertionError("Original must not be decoded")):
                for _ in range(2):
                    response = product_archive_image(self.request(variant="original", slot="other-3"), 123)
                    self.assertTrue(response.streaming)
                    self.assertEqual(response["Content-Type"], "image/png")
                    self.assertEqual(response["Content-Length"], str(len(original)))
                    self.assertEqual(response["Cache-Control"], "private, max-age=86400")
                    self.assertEqual(b"".join(response.streaming_content), original)
                    close_test_response(response)
                head = product_archive_image(self.request("head", variant="original", slot="other-3"), 123)
                self.assertEqual(head.content, b"")
                self.assertEqual(head["Content-Type"], "image/png")
                self.assertEqual(head["Content-Length"], str(len(original)))
            read_image.assert_called_once_with(123, variant="original", slot="other-3")
            for query in ({"revision": "new-revision"}, {"slot": "other-4"}):
                response = product_archive_image(self.request(variant="original", **query), 123)
                self.assertEqual(b"".join(response.streaming_content), original)
                close_test_response(response)
            self.assertEqual(read_image.call_count, 3)
            self.product.is_deleted = True
            self.product.save()
            self.assertEqual(product_archive_image(self.request(variant="original", slot="other-3"), 123).status_code, 404)
            self.assertEqual(read_image.call_count, 3)

    @patch("maijie_mall_api.views_catalog.request_product_image")
    def test_uncached_original_head_only_reads_upstream_headers(self, read_image):
        read_image.return_value = {"body": b"", "content_type": "image/webp", "content_length": "9000000"}
        with TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            response = product_archive_image(self.request("head", variant="original", slot="other-3"), 123)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"")
        self.assertEqual(response["Content-Type"], "image/webp")
        self.assertEqual(response["Content-Length"], "9000000")
        read_image.assert_called_once_with(123, method="HEAD", variant="original", slot="other-3")

    @patch("maijie_mall_api.views_catalog.request_product_image")
    def test_original_failure_can_retry_and_does_not_cache_a_thumbnail_as_original(self, read_image):
        original = b"original-image-bytes"
        read_image.side_effect = [ProductSourceError("unavailable"), {
            "body": original, "content_type": "image/webp", "content_length": str(len(original)),
        }]
        with TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            self.assertEqual(product_archive_image(self.request(variant="original"), 123).status_code, 502)
            response = product_archive_image(self.request(variant="original"), 123)
            self.assertEqual(response["Content-Type"], "image/webp")
            self.assertEqual(b"".join(response.streaming_content), original)
            close_test_response(response)
        self.assertEqual(read_image.call_count, 2)

    @patch("maijie_mall_api.views_catalog.request_product_image")
    def test_original_requires_login(self, read_image):
        response = product_archive_image(self.factory.get("/product-archive-products/123/image", {"variant": "original"}), 123)
        self.assertEqual(response.status_code, 401)
        read_image.assert_not_called()

    @patch("maijie_mall_api.views_catalog.request_product_image")
    def test_original_failure_falls_back_without_poisoning_clear_image_cache(self, read_image):
        output = BytesIO()
        Image.new("RGB", (640, 360), "white").save(output, "JPEG")
        thumbnail = output.getvalue()
        source = {"body": thumbnail, "content_type": "image/jpeg", "content_length": str(len(thumbnail))}
        read_image.side_effect = [ProductSourceError("unavailable"), source, source]
        with TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            fallback = product_archive_image(self.request(variant="detail"), 123)
            self.assertEqual(fallback.content, thumbnail)
            self.assertEqual(fallback["Cache-Control"], "private, max-age=60")
            recovered = product_archive_image(self.request(variant="detail"), 123)
            self.assertEqual(recovered["Cache-Control"], "private, max-age=86400")
            product_archive_image(self.request(variant="preview"), 123)
        self.assertEqual(read_image.call_count, 3)
        self.assertEqual([call.kwargs["variant"] for call in read_image.call_args_list], ["original", "preview", "original"])

    def test_small_original_is_not_upscaled_and_transparency_uses_white_background(self):
        output = BytesIO()
        Image.new("RGBA", (320, 180), (0, 0, 0, 0)).save(output, "PNG")
        for data in product_image_derivatives(output.getvalue()).values():
            with Image.open(BytesIO(data)) as image:
                self.assertEqual(image.size, (320, 180))
                self.assertEqual(image.getpixel((0, 0)), (255, 255, 255))

    def test_large_high_detail_images_respect_pixel_and_byte_limits(self):
        output = BytesIO()
        Image.effect_noise((2800, 1600), 100).convert("RGB").save(output, "PNG")
        for variant, data in product_image_derivatives(output.getvalue()).items():
            edge, max_bytes = PRODUCT_IMAGE_DERIVATIVES[variant]
            self.assertLessEqual(len(data), max_bytes)
            with Image.open(BytesIO(data)) as image:
                self.assertLessEqual(max(image.size), edge)

    @patch("maijie_mall_api.views_catalog.request_product_image")
    def test_missing_product_cannot_read_cached_or_upstream_images(self, read_image):
        self.product.is_deleted = True
        self.product.save()
        self.assertEqual(product_archive_image(self.request(original="1"), 123).status_code, 404)
        read_image.assert_not_called()
