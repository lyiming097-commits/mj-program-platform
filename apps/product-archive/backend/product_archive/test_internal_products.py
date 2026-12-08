import json
from datetime import timedelta
from unittest.mock import patch
from django.test import RequestFactory, TestCase
from django.utils import timezone
from product_identity.service_auth import InternalServiceAuthError
from .internal_products import product_catalog_products_sync as sync
from .models import ProductArchiveCategory as Category, ProductArchiveProduct as Product


class ProductFeedTests(TestCase):
    def setUp(self):
        self.domain = Category.objects.create(key="domain", name="自制设备", level=1)
        self.series = Category.objects.create(key="series", name="讲台", level=2, parent=self.domain)
        self.leaf = Category.objects.create(key="leaf", name="电子讲台", level=3, parent=self.series)

    def create(self, **values):
        return Product.objects.create(name="讲台", unit="台", category_node=self.leaf, **values)

    def request(self, **params):
        return RequestFactory().get("/api/internal/product-catalog/products/sync/", params)

    @patch("product_archive.internal_catalog.validate_internal_service_request", return_value={})
    def test_pages_tombstones_window_and_only_procurement(self, auth):
        a, b, c = self.create(), self.create(lifecycle="淘汰产品"), self.create(deleted_at=timezone.now())
        first = sync(self.request(limit=2))
        data = json.loads(first.content)
        self.assertEqual([r["id"] for r in data["items"]], [a.pk, b.pk])
        self.assertFalse(data["items"][1]["active"])
        self.assertEqual(data["items"][0]["categoryPath"][1]["id"], self.series.pk)
        self.create()
        second = json.loads(sync(self.request(cursor=data["nextCursor"], syncUntil=data["syncUntil"], limit=2)).content)
        self.assertEqual([r["id"] for r in second["items"]], [c.pk])
        self.assertTrue(second["items"][0]["deleted"])
        self.assertIsNone(second["nextCursor"])
        self.assertEqual(first["Cache-Control"], "private, no-store")
        self.assertEqual(auth.call_args.kwargs["allowed_services"], ("procurement-management-backend",))
        for params in ({"cursor": data["nextCursor"]+"x"}, {"cursor": data["nextCursor"], "syncUntil": (timezone.now()-timedelta(days=1)).isoformat()}, {"limit":501}, {"limit":0}, {"limit":[1,2]}, {"q":"x"}):
            self.assertEqual(sync(self.request(**params)).status_code, 400)

    @patch("product_archive.internal_catalog.validate_internal_service_request", return_value={})
    def test_category_rename_move_changes_revision_without_product_edit(self, _auth):
        self.create()
        old = json.loads(sync(self.request()).content)["items"][0]
        self.series.name = "新讲台系列"
        self.series.save()
        new = json.loads(sync(self.request()).content)["items"][0]
        self.assertEqual(new["categoryPath"][1]["id"], old["categoryPath"][1]["id"])
        self.assertNotEqual(new["revision"], old["revision"])
        self.assertGreater(new["updatedAt"], old["updatedAt"])
        domain = Category.objects.create(key="new-domain", name="合作设备", level=1)
        self.series.parent = domain
        self.series.save()
        moved = json.loads(sync(self.request()).content)["items"][0]
        self.assertEqual(moved["categoryPath"][0]["id"], domain.pk)
        self.assertNotEqual(moved["revision"], new["revision"])

    @patch("product_archive.internal_catalog.validate_internal_service_request")
    def test_denied_and_read_only(self, auth):
        auth.side_effect = InternalServiceAuthError("Denied", status_code=403, code="FORBIDDEN")
        self.assertEqual(sync(self.request()).status_code, 403)
        self.assertEqual(sync(RequestFactory().post("/" )).status_code, 405)
