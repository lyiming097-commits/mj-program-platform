import json
from unittest.mock import patch

from django.test import RequestFactory, TestCase
from django.urls import resolve

from .models import AuditLog, Category, Product, ProductMedia
from .product_source import ProductSourceError, _normalize_row, _upsert_products
from .serializers import commodity_card_out, product_out, product_summary_out
from .views_card_covers import product_card_cover


class ProductCardCoverTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.domain = Category.objects.create(name="自制设备")
        self.series = Category.objects.create(name="教室板书系列产品", parent=self.domain)
        self.category = Category.objects.create(name="单板形式板书产品", parent=self.series)
        self.product = Product.objects.create(
            name="书写板", category=self.category, product_archive_id=101,
            commodity_info={"id": 10, "isRepresentative": True}, status="active",
        )
        self.images("cover", "detail-1", "other-1")

    def url(self, slot, archive_id=101):
        return f"/api/maijie-mall/product-archive-products/{archive_id}/image?slot={slot}"

    def images(self, *slots):
        self.product.media.filter(type="image").delete()
        ProductMedia.objects.bulk_create([
            ProductMedia(product=self.product, url=self.url(slot), sort_order=index)
            for index, slot in enumerate(slots)
        ])

    def request(self, slot=None, admin=True, payload=None):
        request = self.factory.put(
            f"/api/maijie-mall/products/{self.product.pk}/card-cover",
            json.dumps({"slot": slot} if payload is None else payload), content_type="application/json",
        )
        request.auth_user_id = "cover-admin" if admin else "cover-reader"
        request.auth_can_use_system_admin = admin
        return request

    def detail(self):
        return {"imageThumb": self.url("cover"), "detailImageThumbs": [self.url("detail-1")],
                "otherImageThumbs": [self.url("other-1")]}

    def read(self):
        self.product.refresh_from_db()
        return product_summary_out(self.product)

    def test_cover_defaults_and_missing_manual_selection(self):
        self.assertEqual(self.read()["card_cover_effective_slot"], "cover")
        self.product.card_cover_slot = "other-1"
        self.product.save(update_fields=["card_cover_slot"])
        self.assertEqual(self.read()["card_cover_source"], "manual")
        self.images("cover", "detail-1")
        self.assertEqual(self.read()["card_cover_effective_slot"], "cover")
        self.images("detail-1")
        self.assertEqual(self.read()["card_cover_source"], "single")
        self.images("detail-1", "other-2")
        self.assertIsNone(self.read()["card_cover_image_url"])
        self.images()
        self.assertIsNone(self.read()["card_cover_image_url"])

    @patch("maijie_mall_api.views_card_covers.request_product_detail")
    def test_set_refresh_reset_and_audit(self, read_detail):
        read_detail.return_value = self.detail()
        response = product_card_cover(self.request("other-1"), self.product.pk)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.read()["card_cover_slot"], "other-1")
        self.assertIn("slot=other-1", self.read()["card_cover_image_url"])
        self.assertEqual(product_out(self.product, detail=True)["commodity_products"][0]["card_cover_slot"], "other-1")
        log = AuditLog.objects.get(object_id=self.product.pk)
        self.assertEqual(log.after_json, {"card_cover_slot": "other-1"})
        read_detail.assert_called_once_with(101, force_refresh=True)
        read_detail.reset_mock()
        self.assertEqual(product_card_cover(self.request(None), self.product.pk).status_code, 200)
        self.assertIsNone(self.read()["card_cover_slot"])
        self.assertEqual(self.read()["card_cover_source"], "archive")
        read_detail.assert_not_called()

    @patch("maijie_mall_api.views_card_covers.request_product_detail")
    def test_new_archive_image_can_be_selected_before_periodic_sync(self, read_detail):
        detail = self.detail()
        detail["otherImageThumbs"].append(self.url("other-2"))
        read_detail.return_value = detail
        response = product_card_cover(self.request("other-2"), self.product.pk)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.read()["card_cover_effective_slot"], "other-2")

    @patch("maijie_mall_api.views_card_covers.request_product_detail")
    def test_permission_and_category_are_enforced(self, read_detail):
        self.assertEqual(product_card_cover(self.request("detail-1", admin=False), self.product.pk).status_code, 403)
        self.product.category = Category.objects.create(name="讲台系列产品", parent=self.domain)
        self.product.save(update_fields=["category"])
        self.assertEqual(product_card_cover(self.request("detail-1"), self.product.pk).status_code, 422)
        read_detail.assert_not_called()

    @patch("maijie_mall_api.views_card_covers.request_product_detail")
    def test_invalid_and_foreign_slots_do_not_change_selection(self, read_detail):
        read_detail.return_value = self.detail()
        for slot in ("size", "detail-5", "other-0", "other-2", "/image", 123, {}):
            with self.subTest(slot=slot):
                self.assertEqual(product_card_cover(self.request(slot), self.product.pk).status_code, 422)
                self.assertIsNone(self.read()["card_cover_slot"])
        self.assertEqual(product_card_cover(self.request(payload={}), self.product.pk).status_code, 422)
        detail = self.detail()
        detail["detailImageThumbs"] = [self.url("detail-1", 202)]
        read_detail.return_value = detail
        self.assertEqual(product_card_cover(self.request("detail-1"), self.product.pk).status_code, 422)

    @patch("maijie_mall_api.views_card_covers.request_product_detail", side_effect=ProductSourceError("unavailable"))
    def test_archive_failure_keeps_existing_preference(self, _read_detail):
        self.product.card_cover_slot = "other-1"
        self.product.save(update_fields=["card_cover_slot"])
        self.assertEqual(product_card_cover(self.request("detail-1"), self.product.pk).status_code, 502)
        self.assertEqual(self.read()["card_cover_slot"], "other-1")

    def test_variant_summary_preserves_gallery_and_independent_covers(self):
        products = [self.product]
        for index in range(6):
            p = Product.objects.create(name=f"款式-{index}", category=self.category,
                                       product_archive_id=200 + index, card_cover_slot="detail-1",
                                       commodity_info={"id": 10, "bindingSortOrder": index + 1})
            ProductMedia.objects.create(product=p, url=self.url("detail-1", 200 + index))
            products.append(p)
        card = commodity_card_out(products)
        self.assertEqual(len(card["commodity_products"]), 7)
        self.assertEqual(len(card["image_urls"]), 3)
        self.assertEqual(card["commodity_products"][1]["card_cover_slot"], "detail-1")
        self.assertIsNone(self.read()["card_cover_slot"])

    def test_archive_sync_keeps_mall_preference_and_uses_replaced_slot(self):
        self.product.card_cover_slot = "detail-1"
        self.product.save(update_fields=["card_cover_slot"])
        row = _normalize_row({
            "id": 101, "product_name": "更新后的书写板", "product_short_name": "更新后的书写板",
            "product_domain": "自制设备", "category_a": "教室板书系列产品", "category_b": "单板形式板书产品",
            "is_active": True, "product_images": [self.url("cover"), self.url("detail-1")],
            "commodity": {"id": 10}, "archive_updated_at": "2026-11-09T10:00:00Z",
        })
        _upsert_products([row])
        self.assertEqual(self.read()["card_cover_slot"], "detail-1")
        self.assertIn("revision=", self.read()["card_cover_image_url"])
        row["product_images"] = [self.url("cover")]
        # Re-normalize the source payload when a slot is removed on the archive.
        row = _normalize_row({"id": 101, "product_name": "书写板", "product_domain": "自制设备",
                              "category_a": "教室板书系列产品", "category_b": "单板形式板书产品",
                              "is_active": True, "product_images": [self.url("cover")], "commodity": {"id": 10}})
        _upsert_products([row])
        self.assertEqual(self.read()["card_cover_effective_slot"], "cover")

    def test_route_uses_dedicated_endpoint_and_missing_product_is_rejected(self):
        match = resolve(f"/api/maijie-mall/products/{self.product.pk}/card-cover")
        self.assertEqual(match.func.__name__, "product_card_cover")
        self.assertEqual(product_card_cover(self.request(), 999999).status_code, 404)
