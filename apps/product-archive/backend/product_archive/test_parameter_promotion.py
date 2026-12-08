import json
from unittest.mock import patch

from django.test import Client, TestCase

from . import views
from .models import (
    ProductArchiveCategoryTree,
    ProductArchiveParameter,
    ProductArchiveProductParameter,
)
from .test_http_contracts import ADMIN_IDENTITY


class ProductParameterPromotionTests(TestCase):
    def setUp(self):
        self.client = Client(HTTP_SEC_FETCH_SITE="same-origin")
        self.client.cookies["mj_auth_token"] = "test-token"
        identity = patch("product_identity.middleware.introspect_auth_token", return_value=ADMIN_IDENTITY)
        identity.start()
        self.addCleanup(identity.stop)
        organization = patch("product_archive.views.get_auth_organization_snapshot", return_value=([], [], 1))
        organization.start()
        self.addCleanup(organization.stop)
        ProductArchiveCategoryTree.objects.create(
            key="default", items=[{"id": "DOMAIN-A", "name": "Domain A", "children": []}],
        )
        self.product = views.upsert_product({
            "kingdeeCode": "PROMOTE-1", "name": "First", "productDomain": "Domain A",
            "parameterOrder": ["UNIQUE-1"],
        })
        self.parameter = views.upsert_product_parameter({
            "id": "UNIQUE-1", "productId": self.product.pk,
            "scope": "unique", "parameterScope": "unique",
            "bid": "Bid text", "tender": "Tender text", "scheme": "Scheme text", "note": "Original note",
        })

    def promote(self, revision=None):
        return self.client.post(
            "/api/product-archive/product-parameters/UNIQUE-1/promote/",
            data=json.dumps({"revision": revision if revision is not None else views.item_revision(self.parameter)}),
            content_type="application/json",
        )

    def test_promote_preserves_product_row_and_can_bind_another_product(self):
        response = self.promote()
        self.assertEqual(response.status_code, 200, response.content)
        body = response.json()
        source_code = body["sharedParameter"]["id"]
        self.parameter.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(self.parameter.code, "UNIQUE-1")
        self.assertEqual(self.parameter.source_parameter_id, source_code)
        self.assertEqual(self.parameter.bid, "Bid text")
        self.assertEqual(self.product.payload["parameterOrder"], ["UNIQUE-1"])
        self.assertEqual(body["item"]["scope"], "shared")
        self.assertEqual(body["sharedParameter"]["productIds"], [self.product.pk])
        self.assertEqual(ProductArchiveParameter.objects.get(code=source_code).note, "Original note")

        second = views.upsert_product({
            "kingdeeCode": "PROMOTE-2", "name": "Second", "productDomain": "Domain A",
        })
        bound = self.client.patch(
            f"/api/product-archive/parameters/{source_code}/bindings/",
            data=json.dumps({
                "revision": body["sharedParameter"]["revision"],
                "addProductIds": [second.pk],
                "removeProductIds": [],
                "productRevisions": {str(second.pk): views.item_revision(second)},
            }),
            content_type="application/json",
        )
        self.assertEqual(bound.status_code, 200, bound.content)
        self.assertEqual(ProductArchiveProductParameter.objects.filter(
            source_parameter_id=source_code, deleted_at__isnull=True,
        ).count(), 2)

    def test_stale_and_repeat_promotion_do_not_create_extra_sources(self):
        stale = self.promote(revision="stale")
        self.assertEqual(stale.status_code, 409)
        self.assertFalse(ProductArchiveParameter.objects.exists())
        self.assertEqual(self.promote().status_code, 200)
        self.parameter.refresh_from_db()
        repeated = self.promote()
        self.assertEqual(repeated.status_code, 409)
        self.assertEqual(ProductArchiveParameter.objects.count(), 1)

    def test_shared_product_copy_cannot_be_downgraded_by_update(self):
        self.assertEqual(self.promote().status_code, 200)
        self.parameter.refresh_from_db()
        response = self.client.patch(
            "/api/product-archive/product-parameters/UNIQUE-1/",
            data=json.dumps({
                "revision": views.item_revision(self.parameter),
                "sourceParameterId": "", "scope": "unique", "parameterScope": "unique",
            }),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400, response.content)
        self.parameter.refresh_from_db()
        self.assertTrue(self.parameter.source_parameter_id)
        self.assertEqual(ProductArchiveParameter.objects.count(), 1)
