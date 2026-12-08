from io import BytesIO
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone
from PIL import Image

from product_identity.service_auth import InternalServiceAuthError

from .models import ProductArchiveProduct


class CatalogOriginalImageTests(TestCase):
    def setUp(self):
        self.product = ProductArchiveProduct.objects.create(
            name="原图测试产品", payload={"imageData": "/files/product_archive/product_images/test.png"},
        )
        self.url = f"/api/internal/product-catalog/products/{self.product.pk}/image-original/"
        self.access = patch("product_archive.internal_catalog.validate_internal_service_request")
        self.validate = self.access.start()
        self.validate.return_value = {"serviceName": "maijie-mall-backend"}
        self.addCleanup(self.access.stop)

    @patch("product_archive.catalog_images.read_image_bytes")
    def test_returns_original_bytes_and_head_without_recompression(self, read_image):
        output = BytesIO()
        Image.new("RGB", (3200, 2000), "white").save(output, "PNG")
        read_image.return_value = output.getvalue()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, output.getvalue())
        self.assertEqual(response["Content-Type"], "image/png")
        self.assertEqual(self.validate.call_args.kwargs["allowed_services"], ("maijie-mall-backend",))
        head = self.client.head(self.url)
        self.assertEqual(head.content, b"")
        self.assertEqual(head["Content-Length"], str(len(output.getvalue())))

    @patch("product_archive.catalog_images.read_image_bytes")
    def test_invalid_slots_and_removed_images_are_not_read(self, read_image):
        self.assertEqual(self.client.get(self.url, {"slot": "../private"}).status_code, 400)
        self.assertEqual(self.client.get(self.url, {"slot": "other-1"}).status_code, 404)
        self.product.deleted_at = timezone.now()
        self.product.save()
        self.assertEqual(self.client.get(self.url).status_code, 404)
        read_image.assert_not_called()

    def test_remote_urls_are_not_fetched(self):
        self.product.payload = {"imageData": "https://example.test/product.png"}
        self.product.save()
        self.assertEqual(self.client.get(self.url).status_code, 404)

    @patch("product_archive.catalog_images.read_image_bytes")
    def test_untrusted_service_cannot_read_original(self, read_image):
        self.validate.side_effect = InternalServiceAuthError("Forbidden", status_code=403, code="FORBIDDEN")
        self.assertEqual(self.client.get(self.url).status_code, 403)
        read_image.assert_not_called()
