import json

from django.test import TestCase

from . import views
from .models import (
    ProductArchiveCategoryTree,
    ProductArchiveCertificate,
    ProductArchiveParameter,
    ProductArchiveProduct,
)
from .test_support import AdminRequestFactory, add_current_revisions


class ProductIdentityContractTests(TestCase):
    def setUp(self):
        self.factory = AdminRequestFactory()
        ProductArchiveCategoryTree.objects.create(
            key="default",
            items=[
                {
                    "id": "DOMAIN-1",
                    "name": "自制设备",
                    "children": [
                        {
                            "id": "LEVEL-1",
                            "name": "显示设备",
                            "children": [{"id": "CATEGORY-1", "name": "交互书写"}],
                        }
                    ],
                }
            ],
        )

    def _request(self, method, path, payload=None):
        body = json.dumps(
            add_current_revisions(path, payload),
            ensure_ascii=False,
        ).encode("utf-8")
        return getattr(self.factory, method)(path, data=body, content_type="application/json")

    def test_create_uses_database_pk_and_strips_legacy_identity_fields(self):
        response = views.products(self._request(
            "post",
            "/api/product-archive/products/",
            {
                "id": "FORGED-INTERNAL-ID",
                "internalId": "FORGED-INTERNAL-ID",
                "kingdeeCode": "KD-NEW-001",
                "sourceKingdee": "KD-FORGED-SOURCE",
                "sourceProductId": 99999,
                "name": "新产品",
                "productDomain": "自制设备",
                "levelTwo": "显示设备",
                "category": "交互书写",
            },
        ))

        self.assertEqual(response.status_code, 201)
        item = json.loads(response.content.decode("utf-8"))["item"]
        self.assertIsInstance(item["id"], int)
        self.assertGreater(item["id"], 0)
        self.assertNotEqual(item["id"], "FORGED-INTERNAL-ID")
        saved = ProductArchiveProduct.objects.get(pk=item["id"])
        self.assertEqual(saved.kingdee_code, "KD-NEW-001")
        self.assertNotIn("sourceKingdee", saved.payload)
        self.assertNotIn("sourceProductId", saved.payload)
        self.assertNotIn("internalId", saved.payload)

    def test_product_detail_rejects_database_pk_change(self):
        product = views.upsert_product({
            "kingdeeCode": "KD-LEGACY-1",
            "name": "旧产品",
            "productDomain": "自制设备",
            "levelTwo": "显示设备",
            "category": "交互书写",
        })
        original_pk = product.pk
        response = views.product_detail(
            self._request(
                "put",
                f"/api/product-archive/products/{product.pk}/",
                {"id": product.pk + 1, "name": "不应改编号"},
            ),
            product.pk,
        )

        self.assertEqual(response.status_code, 400)
        product.refresh_from_db()
        self.assertEqual(product.pk, original_pk)
        self.assertEqual(product.kingdee_code, "KD-LEGACY-1")

    def test_legacy_payload_identity_is_not_used_by_product_serializer(self):
        product = ProductArchiveProduct.objects.create(
            kingdee_code="KD-CANONICAL-1",
            name="历史产品",
            product_domain="自制设备",
            payload={
                "code": "KD-OLD-PAYLOAD",
                "sourceKingdee": "KD-OLD-SOURCE",
                "sourceProductId": 12345,
            },
        )

        response = views.products(self.factory.get("/api/product-archive/products/"))

        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content.decode("utf-8"))
        item = next(row for row in payload["items"] if row["id"] == product.pk)
        self.assertEqual(item["kingdeeCode"], "KD-CANONICAL-1")
        self.assertNotIn("code", item)
        self.assertNotIn("sourceKingdee", item)
        self.assertNotIn("sourceProductId", item)

    def test_product_relationships_are_stored_and_returned_as_integer_pks(self):
        product = views.upsert_product({
            "kingdeeCode": "KD-RELATION-1",
            "name": "关系测试产品",
            "productDomain": "自制设备",
            "levelTwo": "显示设备",
            "category": "交互书写",
        })
        product_parameter = views.upsert_product_parameter({
            "id": "PARAMETER-COPY-1",
            "productId": str(product.pk),
            "productIds": [str(product.pk)],
            "scope": "unique",
        })
        shared_parameter = ProductArchiveParameter.objects.create(
            code="PARAMETER-SHARED-1",
            product_ids=[str(product.pk)],
            payload={"productIds": [str(product.pk)]},
        )
        views.save_parameter_product_ids(shared_parameter, [str(product.pk)])
        certificate = views.upsert_certificate({
            "id": "CERTIFICATE-1",
            "name": "测试证书",
            "productIds": [str(product.pk)],
            "ownerProductId": str(product.pk),
        })

        product_parameter.refresh_from_db()
        shared_parameter.refresh_from_db()
        certificate = ProductArchiveCertificate.objects.get(pk=certificate.pk)
        self.assertEqual(product_parameter.payload["productId"], product.pk)
        self.assertEqual(product_parameter.payload["productIds"], [product.pk])
        self.assertEqual(shared_parameter.product_ids, [product.pk])
        self.assertEqual(shared_parameter.payload["productIds"], [product.pk])
        self.assertEqual(certificate.product_ids, [product.pk])
        self.assertEqual(certificate.payload["ownerProductId"], product.pk)
        self.assertEqual(views.product_parameter_to_dict(product_parameter)["productId"], product.pk)
        self.assertEqual(views.parameter_to_dict(shared_parameter)["productIds"], [product.pk])
        self.assertEqual(views.certificate_to_dict(certificate)["productIds"], [product.pk])
