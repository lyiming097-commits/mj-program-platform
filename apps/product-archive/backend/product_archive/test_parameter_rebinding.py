import json
from unittest.mock import patch

from django.test import Client, TestCase

from . import views
from .models import (
    ProductArchiveCategoryTree,
    ProductArchiveHistory,
    ProductArchiveProductParameter,
)
from .test_http_contracts import ADMIN_IDENTITY


class ProductParameterRebindingTests(TestCase):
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
        self.product = views.upsert_product({"kingdeeCode": "TEST-REBIND", "name": "Test", "productDomain": "Domain A"})
        self.source = views.upsert_parameter({"id": "SHARED", "bid": "Current bid", "tender": "Current tender", "scheme": ""})
        self.old_copy = views.upsert_product_parameter({
            "id": "SHARED-COPY", "productId": self.product.pk, "sourceParameterId": self.source.code,
            "bid": "Old bid", "tender": "Old tender",
        })
        response = self.client.delete(
            f"/api/product-archive/product-parameters/{self.old_copy.code}/",
            data=json.dumps({"revision": views.item_revision(self.old_copy)}), content_type="application/json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.old_copy.refresh_from_db()
        self.assertIsNotNone(self.old_copy.deleted_at)

    def bind(self, rows=None, order=None, revision=None):
        self.product.refresh_from_db()
        payload = {
            "productId": self.product.pk,
            "productRevision": revision if revision is not None else views.item_revision(self.product),
            "parameters": rows if rows is not None else [self.shared_payload()],
        }
        if order is not None:
            payload["parameterOrder"] = order
        return self.client.post(
            "/api/product-archive/product-parameter-bindings/",
            data=json.dumps(payload), content_type="application/json",
        )

    def shared_payload(self, code="SHARED-COPY"):
        return {"id": code, "sourceParameterId": self.source.code, "bid": "Cached bid", "tender": "Cached tender"}

    def test_rebind_after_reload_reuses_unbound_copy_and_current_shared_content(self):
        response = self.bind()
        self.assertEqual(response.status_code, 201, response.content)
        self.old_copy.refresh_from_db()
        self.assertIsNone(self.old_copy.deleted_at)
        self.assertEqual(self.old_copy.bid, "Current bid")
        self.assertEqual(response.json()["items"][0]["id"], self.old_copy.code)
        self.assertEqual(ProductArchiveProductParameter.objects.filter(source_parameter=self.source, product=self.product).count(), 1)
        detail = self.client.get(f"/api/product-archive/products/{self.product.pk}/")
        self.assertEqual(detail.status_code, 200)
        self.assertIn(self.old_copy.code, [row["id"] for row in detail.json()["item"]["parameterRows"]])
        self.assertTrue(ProductArchiveHistory.objects.filter(target_type="product", target_id=str(self.product.pk), action="绑定参数").exists())

    def test_rebind_with_client_suffix_remaps_order_and_keeps_other_product_unchanged(self):
        before = views.upsert_product_parameter({"id": "BEFORE", "productId": self.product.pk, "bid": "B", "tender": "B"})
        after = views.upsert_product_parameter({"id": "AFTER", "productId": self.product.pk, "bid": "A", "tender": "A"})
        other = views.upsert_product({"kingdeeCode": "OTHER", "name": "Other", "productDomain": "Domain A"})
        other_copy = views.upsert_product_parameter({
            "id": "OTHER-COPY", "productId": other.pk, "sourceParameterId": self.source.code,
            "bid": "Other custom bid", "tender": "Other tender",
        })
        other_revision = views.item_revision(other_copy)
        response = self.bind([self.shared_payload("SHARED-COPY-1")], [before.code, "SHARED-COPY-1", after.code])
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.json()["product"]["parameterOrder"], [before.code, self.old_copy.code, after.code])
        self.assertFalse(ProductArchiveProductParameter.objects.filter(code="SHARED-COPY-1").exists())
        other_copy.refresh_from_db()
        self.assertEqual(views.item_revision(other_copy), other_revision)
        self.source.refresh_from_db()
        self.assertEqual(self.source.bid, "Current bid")

    def test_batch_binds_new_and_previously_unbound_parameters(self):
        second = views.upsert_parameter({"id": "SECOND", "bid": "Second bid", "tender": "Second tender"})
        response = self.bind([
            self.shared_payload("SHARED-COPY-1"),
            {"id": "SECOND-COPY", "sourceParameterId": second.code, "bid": "Second bid", "tender": "Second tender"},
        ], ["SECOND-COPY", "SHARED-COPY-1"])
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.json()["product"]["parameterOrder"], ["SECOND-COPY", "SHARED-COPY"])

    def test_active_binding_is_not_overwritten(self):
        self.old_copy.deleted_at = None
        self.old_copy.save()
        response = self.bind([self.shared_payload("FRESH-CODE")])
        self.assertEqual(response.status_code, 409, response.content)
        self.old_copy.refresh_from_db()
        self.assertEqual(self.old_copy.bid, "Old bid")

    def test_unrelated_code_collision_rolls_back_entire_batch(self):
        unrelated = views.upsert_product_parameter({"id": "UNRELATED", "productId": self.product.pk, "bid": "B", "tender": "T"})
        history_count = ProductArchiveHistory.objects.count()
        response = self.bind([self.shared_payload(), {"id": unrelated.code, "bid": "Replacement", "tender": "Replacement"}])
        self.assertEqual(response.status_code, 409, response.content)
        self.old_copy.refresh_from_db()
        unrelated.refresh_from_db()
        self.assertIsNotNone(self.old_copy.deleted_at)
        self.assertEqual(unrelated.bid, "B")
        self.assertEqual(ProductArchiveHistory.objects.count(), history_count)

    def test_rebinding_cannot_claim_another_records_code(self):
        unrelated = views.upsert_product_parameter({"id": "UNRELATED", "productId": self.product.pk, "bid": "B", "tender": "T"})
        response = self.bind([self.shared_payload(unrelated.code)])
        self.assertEqual(response.status_code, 409, response.content)
        self.old_copy.refresh_from_db()
        self.assertIsNotNone(self.old_copy.deleted_at)

    def test_failure_after_restoring_first_copy_rolls_back_data_and_history(self):
        history_count = ProductArchiveHistory.objects.count()
        response = self.bind([
            self.shared_payload(),
            {"id": "INVALID-ROW", "bid": "B", "tender": "T", "tag": "x" * 65},
        ])
        self.assertEqual(response.status_code, 400, response.content)
        self.old_copy.refresh_from_db()
        self.assertIsNotNone(self.old_copy.deleted_at)
        self.assertEqual(self.old_copy.bid, "Old bid")
        self.assertFalse(ProductArchiveProductParameter.objects.filter(code="INVALID-ROW").exists())
        self.assertEqual(ProductArchiveHistory.objects.count(), history_count)

    def test_repeated_unbind_and_rebind_keeps_one_copy(self):
        for index in range(2):
            response = self.bind([self.shared_payload(f"NEW-{index}")])
            self.assertEqual(response.status_code, 201, response.content)
            saved = response.json()["items"][0]
            response = self.client.delete(
                f"/api/product-archive/product-parameters/{saved['id']}/",
                data=json.dumps({"revision": saved["revision"]}), content_type="application/json",
            )
            self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(ProductArchiveProductParameter.objects.filter(source_parameter=self.source, product=self.product).count(), 1)

    def test_batch_cannot_restore_same_shared_parameter_twice(self):
        response = self.bind([self.shared_payload(), self.shared_payload("SHARED-COPY-1")])
        self.assertEqual(response.status_code, 409, response.content)
        self.old_copy.refresh_from_db()
        self.assertIsNotNone(self.old_copy.deleted_at)

    def test_stale_revision_does_not_restore_copy(self):
        response = self.bind(revision="stale")
        self.assertEqual(response.status_code, 409, response.content)
        self.old_copy.refresh_from_db()
        self.assertIsNotNone(self.old_copy.deleted_at)

    def test_deleted_source_cannot_be_rebound(self):
        self.source.deleted_at = self.old_copy.deleted_at
        self.source.save()
        response = self.bind()
        self.assertEqual(response.status_code, 400, response.content)
        self.old_copy.refresh_from_db()
        self.assertIsNotNone(self.old_copy.deleted_at)

    def relation(self, add=(), remove=(), revision=None, product_revision=None):
        self.source.refresh_from_db()
        self.product.refresh_from_db()
        payload = {
            "revision": revision if revision is not None else views.item_revision(self.source),
            "addProductIds": list(add),
            "removeProductIds": list(remove),
            "productRevisions": {
                str(self.product.pk): product_revision if product_revision is not None else views.item_revision(self.product),
            },
        }
        return self.client.patch(
            f"/api/product-archive/parameters/{self.source.code}/bindings/",
            data=json.dumps(payload), content_type="application/json",
        )

    def test_relation_auto_save_preserves_text_and_reuses_copy(self):
        self.assertEqual(self.bind().status_code, 201)
        self.old_copy.refresh_from_db()
        unbound = self.relation(remove=[self.product.pk])
        self.assertEqual(unbound.status_code, 200, unbound.content)
        self.old_copy.refresh_from_db()
        self.assertIsNotNone(self.old_copy.deleted_at)
        rebound = self.relation(add=[self.product.pk])
        self.assertEqual(rebound.status_code, 200, rebound.content)
        self.old_copy.refresh_from_db()
        self.assertIsNone(self.old_copy.deleted_at)
        self.assertEqual(self.old_copy.code, "SHARED-COPY")
        self.assertEqual(self.old_copy.bid, "Current bid")
        self.assertEqual(ProductArchiveProductParameter.objects.filter(source_parameter=self.source, product=self.product).count(), 1)

    def test_relation_rejects_stale_revision_without_change(self):
        self.assertEqual(self.bind().status_code, 201)
        rejected = self.relation(remove=[self.product.pk], revision="stale")
        self.assertEqual(rejected.status_code, 409)
        self.old_copy.refresh_from_db()
        self.assertIsNone(self.old_copy.deleted_at)
