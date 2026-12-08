import json

from django.test import TestCase
from django.utils import timezone

from . import views
from .models import (
    ProductArchiveCategoryTree,
    ProductArchiveCertificate,
    ProductArchiveCertificateProduct,
    ProductArchiveFieldPermissionGroup,
    ProductArchiveHistory,
    ProductArchiveParameter,
    ProductArchiveProduct,
    ProductArchiveProductParameter,
)
from .test_support import AdminRequestFactory, TestEmployee as Employee, add_current_revisions, set_business_identity


class ProductArchiveFinalIntegrityTests(TestCase):
    def setUp(self):
        self.factory = AdminRequestFactory()

    def json_request(self, method, path, payload=None, user_id=""):
        request_method = getattr(self.factory, method.lower())
        body = json.dumps(add_current_revisions(path, payload), ensure_ascii=False).encode("utf-8")
        request = request_method(path, data=body, content_type="application/json")
        if user_id:
            set_business_identity(request, user_id)
        return request

    def get_request(self, path, user_id=""):
        request = self.factory.get(path)
        if user_id:
            set_business_identity(request, user_id)
        return request

    def response_json(self, response):
        return json.loads(response.content.decode("utf-8"))

    def set_domains(self):
        items = [
            {"id": "DOMAIN-A", "name": "Domain A", "children": []},
            {"id": "DOMAIN-B", "name": "Domain B", "children": []},
        ]
        ProductArchiveCategoryTree.objects.update_or_create(
            key="default",
            defaults={"items": items},
        )
        return items

    def create_admin(self, user_id="U-FINAL-ADMIN"):
        employee = Employee.objects.create(user_id=user_id, name="Final Admin")
        ProductArchiveFieldPermissionGroup.objects.create(
            name=views.PRODUCT_ARCHIVE_SYSTEM_ADMIN_GROUP_NAME,
            scopes={"employees": [{"id": user_id, "name": employee.name}]},
            field_permissions={},
        )
        return employee

    def create_scoped_global_editor(self, user_id="U-FINAL-SCOPED"):
        employee = Employee.objects.create(user_id=user_id, name="Scoped Global Editor")
        ProductArchiveFieldPermissionGroup.objects.create(
            name="Global edit within managed domains",
            scopes={
                "employees": [{"id": user_id, "name": employee.name}],
                "managedDomains": [{"id": "DOMAIN-A", "name": "Domain A"}],
            },
            field_permissions={key: "edit" for key in views.product_field_keys()},
        )
        return employee

    def certificate_payload(self, code, product_ids=None, name="Certificate"):
        product_ids = list(product_ids or [])
        return {
            "id": code,
            "name": name,
            "type": "CCC证书",
            "productIds": product_ids,
            "ownerProductId": product_ids[0] if product_ids else "",
            "previewUrl": "data:application/pdf;base64,JVBERi0x",
            "previewFileName": f"{code}.pdf",
            "previewFileType": "application/pdf",
        }

    def test_managed_domains_limit_a_group_with_global_edit_permissions(self):
        self.set_domains()
        editor = self.create_scoped_global_editor()
        allowed_product = views.upsert_product({
            "kingdeeCode": "P-DOMAIN-A",
            "name": "Allowed product",
            "productDomain": "Domain A",
        })
        denied_product = views.upsert_product({
            "kingdeeCode": "P-DOMAIN-B",
            "name": "Denied product",
            "productDomain": "Domain B",
        })

        list_response = views.products(self.get_request(
            "/api/product-archive/products/",
            editor.user_id,
        ))
        denied_detail = views.product_detail(
            self.get_request(
                f"/api/product-archive/products/{denied_product.pk}/",
                editor.user_id,
            ),
            denied_product.pk,
        )
        denied_create = views.products(self.json_request(
            "post",
            "/api/product-archive/products/",
            {
                "kingdeeCode": "P-DOMAIN-B-NEW",
                "name": "Denied new product",
                "productDomain": "Domain B",
            },
            editor.user_id,
        ))
        allowed_create = views.products(self.json_request(
            "post",
            "/api/product-archive/products/",
            {
                "kingdeeCode": "P-DOMAIN-A-NEW",
                "name": "Allowed new product",
                "productDomain": "Domain A",
            },
            editor.user_id,
        ))

        self.assertEqual(list_response.status_code, 200)
        self.assertEqual(
            {item["id"] for item in self.response_json(list_response)["items"]},
            {allowed_product.pk},
        )
        self.assertEqual(denied_detail.status_code, 403)
        self.assertEqual(denied_create.status_code, 403)
        self.assertFalse(ProductArchiveProduct.objects.filter(kingdee_code="P-DOMAIN-B-NEW").exists())
        self.assertEqual(allowed_create.status_code, 201)
        created_product_id = self.response_json(allowed_create)["item"]["id"]
        self.assertIsInstance(created_product_id, int)
        self.assertTrue(ProductArchiveProduct.objects.filter(pk=created_product_id).exists())

    def test_cross_domain_parameter_and_certificate_mutations_are_rejected(self):
        self.set_domains()
        editor = self.create_scoped_global_editor()
        allowed_product = views.upsert_product({"kingdeeCode": "P-A", "name": "Allowed", "productDomain": "Domain A"})
        denied_product = views.upsert_product({"kingdeeCode": "P-B", "name": "Denied", "productDomain": "Domain B"})
        views.upsert_parameter({"id": "SP-CROSS", "bid": "Original shared"})
        views.upsert_product_parameter({
            "id": "PP-SHARED-A",
            "productId": allowed_product.pk,
            "sourceParameterId": "SP-CROSS",
            "bid": "Original shared",
        })
        views.upsert_product_parameter({
            "id": "PP-SHARED-B",
            "productId": denied_product.pk,
            "sourceParameterId": "SP-CROSS",
            "bid": "Original shared",
        })
        denied_parameter = views.upsert_product_parameter({
            "id": "PP-DENIED-EXISTING",
            "productId": denied_product.pk,
            "bid": "Keep product parameter",
        })
        denied_certificate = views.upsert_certificate(self.certificate_payload(
            "CERT-DENIED-EXISTING",
            [denied_product.pk],
            "Keep certificate",
        ))

        parameter_create = views.product_parameters(self.json_request(
            "post",
            "/api/product-archive/product-parameters/",
            {"id": "PP-DENIED-NEW", "productId": denied_product.pk, "bid": "Must not save"},
            editor.user_id,
        ))
        certificate_create = views.certificates(self.json_request(
            "post",
            "/api/product-archive/certificates/",
            self.certificate_payload("CERT-DENIED-NEW", [denied_product.pk], "Must not save"),
            editor.user_id,
        ))

        parameter_detail_responses = [
            views.product_parameter_detail(
                self.get_request(
                    "/api/product-archive/product-parameters/PP-DENIED-EXISTING/",
                    editor.user_id,
                ),
                denied_parameter.code,
            ),
            views.product_parameter_detail(
                self.json_request(
                    "patch",
                    "/api/product-archive/product-parameters/PP-DENIED-EXISTING/",
                    {"bid": "Must not update"},
                    editor.user_id,
                ),
                denied_parameter.code,
            ),
            views.product_parameter_detail(
                self.json_request(
                    "delete",
                    "/api/product-archive/product-parameters/PP-DENIED-EXISTING/",
                    {},
                    editor.user_id,
                ),
                denied_parameter.code,
            ),
        ]
        certificate_detail_responses = [
            views.certificate_detail(
                self.get_request(
                    "/api/product-archive/certificates/CERT-DENIED-EXISTING/",
                    editor.user_id,
                ),
                denied_certificate.code,
            ),
            views.certificate_detail(
                self.json_request(
                    "patch",
                    "/api/product-archive/certificates/CERT-DENIED-EXISTING/",
                    {"name": "Must not update"},
                    editor.user_id,
                ),
                denied_certificate.code,
            ),
            views.certificate_detail(
                self.json_request(
                    "delete",
                    "/api/product-archive/certificates/CERT-DENIED-EXISTING/",
                    {},
                    editor.user_id,
                ),
                denied_certificate.code,
            ),
        ]
        shared_edit = views.parameter_detail(
            self.json_request(
                "patch",
                "/api/product-archive/parameters/SP-CROSS/",
                {"bid": "Must not propagate"},
                editor.user_id,
            ),
            "SP-CROSS",
        )

        self.assertEqual(parameter_create.status_code, 403)
        self.assertEqual(certificate_create.status_code, 403)
        self.assertTrue(all(response.status_code == 403 for response in parameter_detail_responses))
        self.assertTrue(all(response.status_code == 403 for response in certificate_detail_responses))
        self.assertEqual(shared_edit.status_code, 403)
        self.assertFalse(ProductArchiveProductParameter.objects.filter(code="PP-DENIED-NEW").exists())
        self.assertFalse(ProductArchiveCertificate.objects.filter(code="CERT-DENIED-NEW").exists())
        denied_parameter.refresh_from_db()
        denied_certificate.refresh_from_db()
        self.assertEqual(denied_parameter.bid, "Keep product parameter")
        self.assertIsNone(denied_parameter.deleted_at)
        self.assertEqual(denied_certificate.name, "Keep certificate")
        self.assertIsNone(denied_certificate.deleted_at)
        self.assertEqual(ProductArchiveParameter.objects.get(code="SP-CROSS").bid, "Original shared")
        self.assertEqual(
            set(ProductArchiveProductParameter.objects.filter(
                source_parameter_id="SP-CROSS",
            ).values_list("product_id", "bid")),
            {(allowed_product.pk, "Original shared"), (denied_product.pk, "Original shared")},
        )

    def test_scoped_collection_reads_do_not_expose_cross_domain_bindings(self):
        self.set_domains()
        editor = self.create_scoped_global_editor()
        allowed_product = views.upsert_product({"kingdeeCode": "P-READ-A", "name": "Allowed", "productDomain": "Domain A"})
        denied_product = views.upsert_product({"kingdeeCode": "P-READ-B", "name": "Denied", "productDomain": "Domain B"})
        views.upsert_product_parameter({
            "id": "PP-READ-A",
            "productId": allowed_product.pk,
            "bid": "Allowed parameter",
        })
        views.upsert_product_parameter({
            "id": "PP-READ-B",
            "productId": denied_product.pk,
            "bid": "Denied parameter",
        })
        views.upsert_certificate(self.certificate_payload("CERT-READ-A", [allowed_product.pk]))
        views.upsert_certificate(self.certificate_payload("CERT-READ-B", [denied_product.pk]))
        views.upsert_certificate(self.certificate_payload(
            "CERT-READ-MIXED",
            [allowed_product.pk, denied_product.pk],
        ))
        views.upsert_certificate(self.certificate_payload("CERT-READ-UNBOUND"))

        parameter_response = views.product_parameters(self.get_request(
            "/api/product-archive/product-parameters/",
            editor.user_id,
        ))
        certificate_response = views.certificates(self.get_request(
            "/api/product-archive/certificates/",
            editor.user_id,
        ))
        bootstrap_response = views.bootstrap(self.get_request(
            "/api/product-archive/bootstrap/",
            editor.user_id,
        ))

        self.assertEqual(parameter_response.status_code, 200)
        self.assertEqual(certificate_response.status_code, 200)
        self.assertEqual(bootstrap_response.status_code, 200)
        self.assertEqual(
            {item["id"] for item in self.response_json(parameter_response)["items"]},
            {"PP-READ-A"},
        )
        expected_certificates = {"CERT-READ-A", "CERT-READ-UNBOUND"}
        self.assertEqual(
            {item["id"] for item in self.response_json(certificate_response)["items"]},
            expected_certificates,
        )
        bootstrap = self.response_json(bootstrap_response)
        self.assertIn("PP-READ-A", {item["id"] for item in bootstrap["parameters"]})
        self.assertNotIn("PP-READ-B", {item["id"] for item in bootstrap["parameters"]})
        self.assertEqual(
            {item["id"] for item in bootstrap["certificates"]},
            expected_certificates,
        )

    def test_product_delete_and_restore_reject_stale_revisions(self):
        self.set_domains()
        admin = self.create_admin()
        product = views.upsert_product({
            "kingdeeCode": "P-STALE-DELETE",
            "name": "Before concurrent edit",
            "productDomain": "Domain A",
        })
        stale_delete_revision = views.product_to_dict(product)["revision"]
        product.name = "Concurrent edit"
        product.payload = {**product.payload, "name": "Concurrent edit"}
        product.save(update_fields=["name", "payload", "updated_at"])

        stale_delete = views.product_detail(
            self.json_request(
                "delete",
                f"/api/product-archive/products/{product.pk}/",
                {"revision": stale_delete_revision},
                admin.user_id,
            ),
            product.pk,
        )

        self.assertEqual(stale_delete.status_code, 409)
        product.refresh_from_db()
        self.assertIsNone(product.deleted_at)
        self.assertEqual(product.name, "Concurrent edit")

        restore_product = views.upsert_product({
            "kingdeeCode": "P-STALE-RESTORE",
            "name": "Restore target",
            "productDomain": "Domain A",
        })
        pre_delete_revision = views.product_to_dict(restore_product)["revision"]
        delete_response = views.product_detail(
            self.json_request(
                "delete",
                f"/api/product-archive/products/{restore_product.pk}/",
                {"revision": pre_delete_revision},
                admin.user_id,
            ),
            restore_product.pk,
        )
        stale_restore = views.product_detail(
            self.json_request(
                "post",
                f"/api/product-archive/products/{restore_product.pk}/",
                {"restore": True, "revision": pre_delete_revision},
                admin.user_id,
            ),
            restore_product.pk,
        )

        self.assertEqual(delete_response.status_code, 200)
        self.assertEqual(stale_restore.status_code, 409)
        restore_product.refresh_from_db()
        self.assertIsNotNone(restore_product.deleted_at)

    def test_stale_product_revision_rolls_back_product_parameter_batch(self):
        self.set_domains()
        admin = self.create_admin()
        product = views.upsert_product({
            "kingdeeCode": "P-STALE-BATCH",
            "name": "Batch product",
            "productDomain": "Domain A",
        })
        views.upsert_product_parameter({
            "id": "PP-BATCH-EXISTING",
            "productId": product.pk,
            "bid": "Existing",
        })
        product.payload = {**product.payload, "parameterOrder": ["PP-BATCH-EXISTING"]}
        product.save(update_fields=["payload", "updated_at"])
        stale_revision = views.product_to_dict(product)["revision"]
        product.name = "Concurrent batch edit"
        product.payload = {**product.payload, "name": "Concurrent batch edit"}
        product.save(update_fields=["name", "payload", "updated_at"])
        history_count = ProductArchiveHistory.objects.count()

        response = views.product_parameter_bindings(self.json_request(
            "post",
            "/api/product-archive/product-parameter-bindings/",
            {
                "productId": product.pk,
                "productRevision": stale_revision,
                "parameters": [{
                    "id": "PP-BATCH-NEW",
                    "bid": "Must roll back",
                    "tender": "Must roll back",
                    "scheme": "Must roll back",
                }],
                "parameterOrder": ["PP-BATCH-EXISTING", "PP-BATCH-NEW"],
            },
            admin.user_id,
        ))

        self.assertEqual(response.status_code, 409)
        self.assertFalse(ProductArchiveProductParameter.objects.filter(code="PP-BATCH-NEW").exists())
        self.assertTrue(ProductArchiveProductParameter.objects.filter(code="PP-BATCH-EXISTING").exists())
        product.refresh_from_db()
        self.assertEqual(product.payload.get("parameterOrder"), ["PP-BATCH-EXISTING"])
        self.assertEqual(product.name, "Concurrent batch edit")
        self.assertEqual(ProductArchiveHistory.objects.count(), history_count)

    def test_shared_parameter_binding_persists_order_containing_new_copy_id(self):
        self.set_domains()
        admin = self.create_admin()
        product = views.upsert_product({
            "kingdeeCode": "P-SHARED-ORDER",
            "name": "Shared order",
            "productDomain": "Domain A",
        })
        views.upsert_product_parameter({
            "id": "PP-ORDER-EXISTING",
            "productId": product.pk,
            "bid": "Existing",
        })
        product.payload = {**product.payload, "parameterOrder": ["PP-ORDER-EXISTING"]}
        product.save(update_fields=["payload", "updated_at"])
        product_revision = views.product_to_dict(product)["revision"]
        new_copy_id = "PP-ORDER-NEW-SHARED-COPY"

        response = views.shared_parameter_bindings(self.json_request(
            "post",
            "/api/product-archive/parameter-bindings/",
            {
                "parameter": {
                    "id": "SP-ORDER-NEW",
                    "scope": "shared",
                    "bid": "Shared bid",
                    "tender": "Shared tender",
                    "scheme": "Shared scheme",
                },
                "productIds": [product.pk],
                "copyIds": {str(product.pk): new_copy_id},
                "productOrders": {
                    str(product.pk): ["PP-ORDER-EXISTING", new_copy_id],
                },
                "productRevisions": {str(product.pk): product_revision},
            },
            admin.user_id,
        ))

        self.assertEqual(response.status_code, 201)
        copy = ProductArchiveProductParameter.objects.get(code=new_copy_id)
        self.assertEqual(copy.product_id, product.pk)
        self.assertEqual(copy.source_parameter_id, "SP-ORDER-NEW")
        product.refresh_from_db()
        self.assertEqual(
            product.payload.get("parameterOrder"),
            ["PP-ORDER-EXISTING", new_copy_id],
        )

    def test_replace_all_rejects_non_object_rows_without_mutating_data(self):
        categories = self.set_domains()
        admin = self.create_admin()
        views.upsert_product({
            "kingdeeCode": "P-REPLACE-KEEP",
            "name": "Keep product",
            "productDomain": "Domain A",
        })
        views.upsert_parameter({"id": "SP-REPLACE-KEEP", "bid": "Keep parameter"})
        views.upsert_certificate(self.certificate_payload("CERT-REPLACE-KEEP"))

        base_payload = {
            "products": [{
                "kingdeeCode": "P-REPLACE-NEW",
                "name": "Must not save",
                "productDomain": "Domain A",
            }],
            "parameters": [],
            "certificates": [],
            "categories": categories,
        }
        invalid_values = {
            "products": "invalid product",
            "parameters": None,
            "certificates": 42,
            "categories": [],
        }
        for collection, invalid_value in invalid_values.items():
            with self.subTest(collection=collection):
                payload = {key: list(value) for key, value in base_payload.items()}
                payload[collection].append(invalid_value)
                response = views.replace_all(self.json_request(
                    "post",
                    "/api/product-archive/replace-all/",
                    payload,
                    admin.user_id,
                ))

                self.assertEqual(response.status_code, 400)
                self.assertTrue(ProductArchiveProduct.objects.filter(
                    kingdee_code="P-REPLACE-KEEP",
                    name="Keep product",
                    deleted_at__isnull=True,
                ).exists())
                self.assertFalse(ProductArchiveProduct.objects.filter(kingdee_code="P-REPLACE-NEW").exists())
                self.assertTrue(ProductArchiveParameter.objects.filter(
                    code="SP-REPLACE-KEEP",
                    bid="Keep parameter",
                    deleted_at__isnull=True,
                ).exists())
                self.assertTrue(ProductArchiveCertificate.objects.filter(
                    code="CERT-REPLACE-KEEP",
                    deleted_at__isnull=True,
                ).exists())
                self.assertEqual(
                    ProductArchiveCategoryTree.objects.get(key="default").items,
                    categories,
                )

    def test_replace_all_preserves_recycle_bin_relations(self):
        categories = self.set_domains()
        admin = self.create_admin()
        product = views.upsert_product({
            "kingdeeCode": "P-RECYCLE-RELATION",
            "name": "Relation target",
            "productDomain": "Domain A",
        })
        shared = views.upsert_parameter({
            "id": "SP-RECYCLE-RELATION",
            "bid": "Shared relation",
        })
        deleted_parameter = views.upsert_product_parameter({
            "id": "PP-RECYCLE-RELATION",
            "productId": product.pk,
            "sourceParameterId": shared.code,
            "bid": "Deleted product parameter",
        })
        deleted_certificate = views.upsert_certificate(self.certificate_payload(
            "CERT-RECYCLE-RELATION",
            [product.pk],
        ))
        deleted_at = timezone.now()
        ProductArchiveProductParameter.objects.filter(pk=deleted_parameter.pk).update(
            deleted_at=deleted_at,
        )
        ProductArchiveCertificate.objects.filter(pk=deleted_certificate.pk).update(
            deleted_at=deleted_at,
        )
        product_pk = product.pk
        shared_pk = shared.pk
        parameter_pk = deleted_parameter.pk
        certificate_pk = deleted_certificate.pk
        binding_pk = ProductArchiveCertificateProduct.objects.get(
            certificate_id=deleted_certificate.code,
            product_id=product.pk,
        ).pk

        response = views.replace_all(self.json_request(
            "post",
            "/api/product-archive/replace-all/",
            {
                "products": [{
                    "id": product.pk,
                    "name": "Relation target after replace",
                    "productDomain": "Domain A",
                }],
                "parameters": [{
                    "id": shared.code,
                    "scope": "shared",
                    "bid": "Shared relation after replace",
                }],
                "certificates": [],
                "categories": categories,
            },
            admin.user_id,
        ))

        self.assertEqual(response.status_code, 200)
        deleted_parameter.refresh_from_db()
        deleted_certificate.refresh_from_db()
        self.assertEqual(deleted_parameter.pk, parameter_pk)
        self.assertIsNotNone(deleted_parameter.deleted_at)
        self.assertEqual(deleted_parameter.product_id, product.pk)
        self.assertEqual(deleted_parameter.source_parameter_id, shared.code)
        self.assertEqual(deleted_parameter.product.pk, product_pk)
        self.assertEqual(deleted_parameter.source_parameter.pk, shared_pk)
        self.assertEqual(deleted_certificate.pk, certificate_pk)
        self.assertIsNotNone(deleted_certificate.deleted_at)
        binding = ProductArchiveCertificateProduct.objects.get(pk=binding_pk)
        self.assertEqual(binding.certificate_id, deleted_certificate.code)
        self.assertEqual(binding.product_id, product.pk)
        self.assertEqual(binding.certificate.pk, certificate_pk)
        self.assertEqual(binding.product.pk, product_pk)
