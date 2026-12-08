import json
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.test.utils import override_settings

from . import views
from .models import (
    ProductArchiveCertificate,
    ProductArchiveCategoryTree,
    ProductArchiveFieldDefinition,
    ProductArchiveFieldPermissionGroup,
    ProductArchiveHistory,
    ProductArchiveParameter,
    ProductArchiveProductParameter,
    ProductArchiveProduct,
)
from .test_support import (
    AdminRequestFactory,
    TestEmployee as Employee,
    add_current_revisions,
    close_response_resources,
    set_business_identity,
)


class ProductArchiveBackendTests(TestCase):
    def setUp(self):
        self.factory = AdminRequestFactory()

    def json_request(self, method, path, payload=None):
        request_method = getattr(self.factory, method.lower())
        body = json.dumps(add_current_revisions(path, payload), ensure_ascii=False).encode("utf-8")
        return request_method(path, data=body, content_type="application/json")

    def authed_json_request(self, method, path, user_id, payload=None):
        request = self.json_request(method, path, payload)
        return set_business_identity(request, user_id)

    def authed_get(self, path, user_id):
        request = self.factory.get(path)
        return set_business_identity(request, user_id)

    def authed_delete(self, path, user_id):
        request = self.factory.delete(path)
        return set_business_identity(request, user_id)

    def response_json(self, response):
        return json.loads(response.content.decode("utf-8"))

    def test_replace_all_and_bootstrap_roundtrip(self):
        seeded_product = views.upsert_product({"kingdeeCode": "P-001", "name": "待覆盖产品"})
        product_id = seeded_product.pk
        payload = {
            "products": [
                {
                    "id": product_id,
                    "kingdeeCode": "P-001",
                    "code": "KINGDEE-001",
                    "name": "测试产品",
                    "shortName": "测品",
                    "model": "MODEL-1",
                    "brand": "迈杰",
                    "unit": "台",
                    "productDomain": "自制设备",
                    "levelTwo": "显示设备",
                    "category": "交互书写",
                    "lifecycle": "成熟产品",
                    "documentUrls": {"brochure": "https://example.com/a.pdf"},
                }
            ],
            "parameters": [
                {
                    "id": "PARA-001",
                    "bid": "投标参数",
                    "tender": "招标参数",
                    "scheme": "方案参数",
                    "tags": ["核心项"],
                    "tag": "核心项",
                    "scope": "shared",
                    "parameterScope": "shared",
                    "productIds": [product_id],
                }
            ],
            "certificates": [
                {
                    "id": "CERT-001",
                    "name": "节能证书",
                    "type": "节能材料",
                    "productIds": [product_id],
                    "ownerProductId": product_id,
                    "materialTags": ["P-001", "自制设备"],
                    "previewUrl": "data:application/pdf;base64,JVBERi0x",
                    "previewFileName": "节能证书.pdf",
                    "previewFileType": "application/pdf",
                    "expireDate": "长期有效",
                }
            ],
            "history": [
                {"id": "H-001", "targetType": "product", "targetId": product_id, "action": "初始化"}
            ],
            "categories": [{
                "id": "PC-1",
                "name": "自制设备",
                "children": [{
                    "id": "PSC-1",
                    "name": "显示设备",
                    "children": [{"id": "PTC-1", "name": "交互书写"}],
                }],
            }],
        }

        response = views.replace_all(self.json_request("post", "/api/product-archive/replace-all/", payload))
        self.assertEqual(response.status_code, 200)
        data = self.response_json(response)
        self.assertEqual(len(data["products"]), 1)
        self.assertEqual(len(data["parameters"]), 2)
        self.assertEqual(len(data["certificates"]), 1)
        internal_product_id = data["products"][0]["id"]
        self.assertIsInstance(internal_product_id, int)
        self.assertEqual(internal_product_id, product_id)
        self.assertEqual(data["certificates"][0]["type"], "节能证书")
        self.assertEqual(data["certificates"][0]["previewFileName"], "节能证书.pdf")
        self.assertEqual(data["certificates"][0]["productIds"], [internal_product_id])

        bootstrap = self.response_json(views.bootstrap(self.factory.get("/api/product-archive/bootstrap/")))
        self.assertEqual(bootstrap["products"][0]["kingdeeCode"], "P-001")
        self.assertTrue(any(item["scope"] == "shared" and item["productIds"] == [internal_product_id] for item in bootstrap["parameters"]))
        self.assertTrue(any(
            item.get("parameterStorage") == "product"
            and item["scope"] == "shared"
            and item["productIds"] == [internal_product_id]
            for item in bootstrap["parameters"]
        ))
        self.assertEqual(bootstrap["certificates"][0]["ownerProductId"], internal_product_id)

    def test_product_internal_id_is_immutable(self):
        product = views.upsert_product({"kingdeeCode": "P-OLD", "name": "旧产品"})
        product_id = product.pk
        views.upsert_product_parameter({"id": "PARA-001", "productIds": [product_id]})
        views.upsert_certificate({"id": "CERT-001", "type": "CCC证书", "ownerProductId": product_id, "productIds": [product_id]})
        views.upsert_history({"id": "H-001", "targetType": "product", "targetId": product_id, "action": "测试"})

        response = views.product_detail(
            self.json_request("put", f"/api/product-archive/products/{product_id}/", {"kingdeeCode": "P-NEW", "name": "新产品"}),
            product_id,
        )
        self.assertEqual(response.status_code, 400)

        self.assertTrue(ProductArchiveProduct.objects.filter(kingdee_code="P-OLD").exists())
        self.assertFalse(ProductArchiveProduct.objects.filter(kingdee_code="P-NEW").exists())
        self.assertEqual(ProductArchiveProductParameter.objects.get(code="PARA-001").product_id, product_id)
        certificate = ProductArchiveCertificate.objects.get(code="CERT-001")
        self.assertEqual(certificate.owner_product_id, product_id)
        self.assertEqual(certificate.product_ids, [product_id])

    def test_product_delete_moves_to_recycle_bin_and_restore_keeps_bindings(self):
        views.synchronize_category_records([{"id": "restore-domain", "name": "自制设备", "children": []}])
        product_one = views.upsert_product({"kingdeeCode": "P-001", "name": "产品1", "productDomain": "自制设备"})
        product_two = views.upsert_product({"kingdeeCode": "P-002", "name": "产品2", "productDomain": "自制设备"})
        product_one_id, product_two_id = product_one.pk, product_two.pk
        views.upsert_product_parameter({"id": "PARA-001", "productIds": [product_one_id]})
        views.upsert_product_parameter({"id": "PARA-002", "productIds": [product_two_id]})
        views.upsert_certificate({"id": "CERT-001", "type": "检测报告", "ownerProductId": product_one_id, "productIds": [product_one_id, product_two_id]})

        response = views.product_detail(self.factory.delete(f"/api/product-archive/products/{product_one_id}/"), product_one_id)
        self.assertEqual(response.status_code, 200)

        product = ProductArchiveProduct.objects.get(kingdee_code="P-001")
        self.assertIsNotNone(product.deleted_at)
        self.assertIsNone(ProductArchiveProductParameter.objects.get(code="PARA-001").product_id)
        self.assertEqual(ProductArchiveProductParameter.objects.get(code="PARA-002").product_id, product_two_id)
        certificate = ProductArchiveCertificate.objects.get(code="CERT-001")
        self.assertEqual(certificate.owner_product_id, product_two_id)
        self.assertEqual(certificate.product_ids, [product_two_id])

        active = self.response_json(views.products(self.factory.get("/api/product-archive/products/")))
        self.assertEqual([item["id"] for item in active["items"]], [product_two_id])
        self.assertEqual(active["items"][0]["name"], "产品2")
        deleted = self.response_json(views.products(self.factory.get("/api/product-archive/products/?onlyDeleted=1")))
        self.assertEqual(deleted["items"][0]["id"], product_one_id)
        self.assertTrue(deleted["items"][0]["deleted"])

        restore_response = views.product_detail(
            self.json_request("post", f"/api/product-archive/products/{product_one_id}/", {"restore": True}),
            product_one_id,
        )
        self.assertEqual(restore_response.status_code, 200)
        ProductArchiveProduct.objects.get(kingdee_code="P-001").refresh_from_db()
        self.assertIsNone(ProductArchiveProduct.objects.get(kingdee_code="P-001").deleted_at)
        self.assertEqual(ProductArchiveProductParameter.objects.get(code="PARA-001").product_id, product_one_id)
        certificate.refresh_from_db()
        self.assertEqual(certificate.owner_product_id, product_one_id)
        self.assertEqual(certificate.product_ids, [product_one_id, product_two_id])
        history_actions = list(ProductArchiveHistory.objects.filter(target_type="product", target_id=str(product_one_id)).values_list("action", flat=True))
        self.assertIn("删除产品档案", history_actions)
        self.assertIn("恢复产品档案", history_actions)

    def test_parameter_and_certificate_delete_restore_recycle_bin(self):
        views.upsert_parameter({"id": "PARA-001", "bid": "投标参数"})
        views.upsert_certificate({"id": "CERT-001", "name": "检测材料", "type": "检测报告"})

        parameter_delete = views.parameter_detail(self.factory.delete("/api/product-archive/parameters/PARA-001/"), "PARA-001")
        certificate_delete = views.certificate_detail(self.factory.delete("/api/product-archive/certificates/CERT-001/"), "CERT-001")
        self.assertEqual(parameter_delete.status_code, 200)
        self.assertEqual(certificate_delete.status_code, 200)
        self.assertEqual(self.response_json(views.parameters(self.factory.get("/api/product-archive/parameters/")))["items"], [])
        self.assertEqual(self.response_json(views.certificates(self.factory.get("/api/product-archive/certificates/")))["items"], [])
        self.assertEqual(self.response_json(views.parameters(self.factory.get("/api/product-archive/parameters/?onlyDeleted=1")))["items"][0]["id"], "PARA-001")
        self.assertEqual(self.response_json(views.certificates(self.factory.get("/api/product-archive/certificates/?onlyDeleted=1")))["items"][0]["id"], "CERT-001")

        parameter_restore = views.parameter_detail(
            self.json_request("post", "/api/product-archive/parameters/PARA-001/", {"restore": True}),
            "PARA-001",
        )
        certificate_restore = views.certificate_detail(
            self.json_request("post", "/api/product-archive/certificates/CERT-001/", {"restore": True}),
            "CERT-001",
        )
        self.assertEqual(parameter_restore.status_code, 200)
        self.assertEqual(certificate_restore.status_code, 200)
        self.assertFalse(self.response_json(parameter_restore)["item"]["deleted"])
        self.assertFalse(self.response_json(certificate_restore)["item"]["deleted"])

    def test_shared_parameter_delete_unbinds_product_copies_and_orders(self):
        product_one = views.upsert_product({"kingdeeCode": "P-001", "name": "产品1"})
        product_two = views.upsert_product({"kingdeeCode": "P-002", "name": "产品2"})
        product_one_id, product_two_id = product_one.pk, product_two.pk
        product_one.payload = {"parameterOrder": [f"PARA-001__{product_one_id}", "KEEP-001", "PARA-001"]}
        product_one.save(update_fields=["payload", "updated_at"])
        product_two.payload = {"parameterOrder": [f"PARA-001__{product_two_id}"]}
        product_two.save(update_fields=["payload", "updated_at"])
        views.upsert_parameter({"id": "PARA-001", "bid": "投标参数", "tender": "招标参数", "scheme": "方案参数"})
        views.upsert_product_parameter({
            "id": f"PARA-001__{product_one_id}",
            "sourceParameterId": "PARA-001",
            "productId": product_one_id,
            "productIds": [product_one_id],
            "bid": "投标参数",
            "tender": "招标参数",
            "scheme": "方案参数",
        })
        views.upsert_product_parameter({
            "id": f"PARA-001__{product_two_id}",
            "sourceParameterId": "PARA-001",
            "productId": product_two_id,
            "productIds": [product_two_id],
            "bid": "投标参数",
            "tender": "招标参数",
            "scheme": "方案参数",
        })

        response = views.parameter_detail(self.factory.delete("/api/product-archive/parameters/PARA-001/"), "PARA-001")
        self.assertEqual(response.status_code, 200)
        data = self.response_json(response)
        self.assertCountEqual(data["unboundParameterIds"], [f"PARA-001__{product_one_id}", f"PARA-001__{product_two_id}"])
        self.assertCountEqual(data["unboundProductIds"], [str(product_one_id), str(product_two_id)])
        self.assertIsNotNone(ProductArchiveParameter.objects.get(code="PARA-001").deleted_at)
        self.assertIsNotNone(ProductArchiveProductParameter.objects.get(code=f"PARA-001__{product_one_id}").deleted_at)
        self.assertIsNotNone(ProductArchiveProductParameter.objects.get(code=f"PARA-001__{product_two_id}").deleted_at)
        self.assertEqual(ProductArchiveProduct.objects.get(kingdee_code="P-001").payload["parameterOrder"], ["KEEP-001"])
        self.assertEqual(ProductArchiveProduct.objects.get(kingdee_code="P-002").payload["parameterOrder"], [])

    def test_certificate_rejects_video_attachment(self):
        response = views.certificates(
            self.json_request(
                "post",
                "/api/product-archive/certificates/",
                {
                    "id": "CERT-VIDEO",
                    "name": "视频附件",
                    "type": "检测报告",
                    "previewUrl": "data:video/mp4;base64,AAAA",
                    "previewFileName": "demo.mp4",
                    "previewFileType": "video/mp4",
                },
            )
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("仅支持图片、PDF", self.response_json(response)["message"])

    def test_certificate_requires_type_and_attachment(self):
        missing_type = views.certificates(
            self.json_request(
                "post",
                "/api/product-archive/certificates/",
                {
                    "id": "CERT-NO-TYPE",
                    "name": "缺少类型",
                    "previewUrl": "data:application/pdf;base64,JVBERi0x",
                    "previewFileName": "证书.pdf",
                    "previewFileType": "application/pdf",
                },
            )
        )
        self.assertEqual(missing_type.status_code, 400)
        self.assertIn("证书类型必填", self.response_json(missing_type)["message"])

        missing_attachment = views.certificates(
            self.json_request(
                "post",
                "/api/product-archive/certificates/",
                {
                    "id": "CERT-NO-FILE",
                    "name": "缺少附件",
                    "type": "CCC证书",
                },
            )
        )
        self.assertEqual(missing_attachment.status_code, 400)
        self.assertIn("材料附件必填", self.response_json(missing_attachment)["message"])

    def test_file_upload_stores_under_product_archive_files(self):
        with TemporaryDirectory() as temp_dir:
            with override_settings(BASE_DIR=Path(temp_dir)):
                upload = SimpleUploadedFile("产品图.png", b"\x89PNG\r\n\x1a\n", content_type="image/png")
                response = views.product_archive_file_upload(
                    self.factory.post(
                        "/api/product-archive/files/upload/",
                        {"kind": "product-image", "file": upload},
                    )
                )
                self.assertEqual(response.status_code, 201)
                item = self.response_json(response)["item"]
                self.assertTrue(item["url"].startswith("/files/product_archive/product_images/"))
                self.assertTrue(item["path"].startswith("product_archive/product_images/"))
                self.assertTrue((Path(temp_dir) / "files" / item["path"]).exists())

                download_response = views.product_archive_file_download(
                    self.factory.get(item["url"]),
                    item["relativePath"],
                )
                self.assertEqual(download_response.status_code, 200)
                close_response_resources(download_response)

    def test_file_upload_rejects_unsupported_certificate_attachment(self):
        upload = SimpleUploadedFile("演示.mp4", b"video", content_type="video/mp4")
        response = views.product_archive_file_upload(
            self.factory.post(
                "/api/product-archive/files/upload/",
                {"kind": "certificate-attachment", "file": upload},
            )
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("仅支持图片、PDF", self.response_json(response)["message"])

    def test_product_create_delete_restore_uses_product_permission(self):
        ProductArchiveCategoryTree.objects.create(
            key="default",
            items=[{"id": "PC-PERM", "name": "自制设备", "children": []}],
        )
        normal_employee = Employee.objects.create(user_id="U-PROD-NORMAL", name="普通产品用户")
        creator_employee = Employee.objects.create(user_id="U-PROD-CREATOR", name="产品增删用户")
        admin_employee = Employee.objects.create(user_id="U-PROD-ADMIN", name="产品管理员")
        ProductArchiveFieldPermissionGroup.objects.create(
            name="系统管理员",
            scopes={"employees": [{"id": admin_employee.user_id, "name": admin_employee.name}]},
            field_permissions={},
        )
        ProductArchiveFieldPermissionGroup.objects.create(
            name="产品增删组",
            scopes={"employees": [{"id": creator_employee.user_id, "name": creator_employee.name}]},
            field_permissions={"productCreateDelete": "edit", "name": "readonly"},
        )

        denied_create = views.products(self.authed_json_request(
            "post",
            "/api/product-archive/products/",
            normal_employee.user_id,
            {"kingdeeCode": "P-ADMIN", "name": "管理员产品", "productDomain": "自制设备"},
        ))
        self.assertEqual(denied_create.status_code, 403)

        creator_create = views.products(self.authed_json_request(
            "post",
            "/api/product-archive/products/",
            creator_employee.user_id,
            {"kingdeeCode": "P-CREATOR", "name": "不应写入名称", "productDomain": "自制设备"},
        ))
        self.assertEqual(creator_create.status_code, 201)
        creator_id = self.response_json(creator_create)["item"]["id"]
        self.assertIsInstance(creator_id, int)
        self.assertEqual(ProductArchiveProduct.objects.get(pk=creator_id).name, "")

        creator_delete = views.product_detail(
            self.authed_delete(f"/api/product-archive/products/{creator_id}/", creator_employee.user_id),
            creator_id,
        )
        self.assertEqual(creator_delete.status_code, 200)

        creator_restore = views.product_detail(
            self.authed_json_request("post", f"/api/product-archive/products/{creator_id}/", creator_employee.user_id, {"restore": True}),
            creator_id,
        )
        self.assertEqual(creator_restore.status_code, 200)

        allowed_create = views.products(self.authed_json_request(
            "post",
            "/api/product-archive/products/",
            admin_employee.user_id,
            {"kingdeeCode": "P-ADMIN", "name": "管理员产品", "productDomain": "自制设备"},
        ))
        self.assertEqual(allowed_create.status_code, 201)
        admin_product_id = self.response_json(allowed_create)["item"]["id"]

        denied_delete = views.product_detail(
            self.authed_delete(f"/api/product-archive/products/{admin_product_id}/", normal_employee.user_id),
            admin_product_id,
        )
        self.assertEqual(denied_delete.status_code, 403)

        allowed_delete = views.product_detail(
            self.authed_delete(f"/api/product-archive/products/{admin_product_id}/", admin_employee.user_id),
            admin_product_id,
        )
        self.assertEqual(allowed_delete.status_code, 200)

        denied_restore = views.product_detail(
            self.authed_json_request("post", f"/api/product-archive/products/{admin_product_id}/", normal_employee.user_id, {"restore": True}),
            admin_product_id,
        )
        self.assertEqual(denied_restore.status_code, 403)

        allowed_restore = views.product_detail(
            self.authed_json_request("post", f"/api/product-archive/products/{admin_product_id}/", admin_employee.user_id, {"restore": True}),
            admin_product_id,
        )
        self.assertEqual(allowed_restore.status_code, 200)

    def test_parameter_and_certificate_module_readonly_can_read_but_not_manage(self):
        employee = Employee.objects.create(user_id="U-PARAM-READ", name="参数只读")
        ProductArchiveFieldPermissionGroup.objects.create(
            name="参数只读组",
            scopes={"employees": [{"id": employee.user_id, "name": employee.name}]},
            field_permissions={"parameterInfo": "readonly", "certificateInfo": "readonly"},
        )
        views.upsert_parameter({"id": "PARA-READ", "bid": "投标", "tender": "招标", "scheme": "方案"})
        views.upsert_certificate({"id": "CERT-READ", "name": "只读证书", "type": "检测报告"})

        list_response = views.parameters(self.authed_get("/api/product-archive/parameters/", employee.user_id))
        self.assertEqual(list_response.status_code, 200)
        self.assertEqual(self.response_json(list_response)["items"][0]["id"], "PARA-READ")
        certificate_list_response = views.certificates(self.authed_get("/api/product-archive/certificates/", employee.user_id))
        self.assertEqual(certificate_list_response.status_code, 200)
        self.assertEqual(self.response_json(certificate_list_response)["items"][0]["id"], "CERT-READ")

        denied_create = views.parameters(self.authed_json_request(
            "post",
            "/api/product-archive/parameters/",
            employee.user_id,
            {"id": "PARA-DENIED", "bid": "投标", "tender": "招标", "scheme": "方案"},
        ))
        self.assertEqual(denied_create.status_code, 403)

        denied_update = views.parameter_detail(
            self.authed_json_request(
                "put",
                "/api/product-archive/parameters/PARA-READ/",
                employee.user_id,
                {"id": "PARA-READ", "bid": "新投标", "tender": "招标", "scheme": "方案"},
            ),
            "PARA-READ",
        )
        self.assertEqual(denied_update.status_code, 403)

        denied_delete = views.parameter_detail(
            self.authed_delete("/api/product-archive/parameters/PARA-READ/", employee.user_id),
            "PARA-READ",
        )
        self.assertEqual(denied_delete.status_code, 403)

        denied_certificate_create = views.certificates(self.authed_json_request(
            "post",
            "/api/product-archive/certificates/",
            employee.user_id,
            {
                "id": "CERT-DENIED",
                "name": "只读拒绝",
                "type": "CCC证书",
                "previewUrl": "data:application/pdf;base64,JVBERi0x",
                "previewFileName": "证书.pdf",
                "previewFileType": "application/pdf",
            },
        ))
        self.assertEqual(denied_certificate_create.status_code, 403)

        denied_certificate_delete = views.certificate_detail(
            self.authed_delete("/api/product-archive/certificates/CERT-READ/", employee.user_id),
            "CERT-READ",
        )
        self.assertEqual(denied_certificate_delete.status_code, 403)

    def test_parameter_and_certificate_module_manage_allows_writes(self):
        employee = Employee.objects.create(user_id="U-MODULE-MANAGE", name="模块管理")
        ProductArchiveFieldPermissionGroup.objects.create(
            name="模块管理组",
            scopes={"employees": [{"id": employee.user_id, "name": employee.name}]},
            field_permissions={"parameterInfo": "edit", "certificateInfo": "edit"},
        )

        parameter_create = views.parameters(self.authed_json_request(
            "post",
            "/api/product-archive/parameters/",
            employee.user_id,
            {"id": "PARA-MANAGE", "bid": "投标", "tender": "招标", "scheme": "方案"},
        ))
        self.assertEqual(parameter_create.status_code, 201)

        certificate_create = views.certificates(self.authed_json_request(
            "post",
            "/api/product-archive/certificates/",
            employee.user_id,
            {
                "id": "CERT-MANAGE",
                "name": "管理证书",
                "type": "CCC证书",
                "previewUrl": "data:application/pdf;base64,JVBERi0x",
                "previewFileName": "证书.pdf",
                "previewFileType": "application/pdf",
            },
        ))
        self.assertEqual(certificate_create.status_code, 201)

        parameter_delete = views.parameter_detail(
            self.authed_delete("/api/product-archive/parameters/PARA-MANAGE/", employee.user_id),
            "PARA-MANAGE",
        )
        certificate_delete = views.certificate_detail(
            self.authed_delete("/api/product-archive/certificates/CERT-MANAGE/", employee.user_id),
            "CERT-MANAGE",
        )
        self.assertEqual(parameter_delete.status_code, 200)
        self.assertEqual(certificate_delete.status_code, 200)

    def test_replace_all_validation_error_rolls_back(self):
        views.upsert_product({"kingdeeCode": "P-KEEP", "name": "保留产品"})

        response = views.replace_all(
            self.json_request(
                "post",
                "/api/product-archive/replace-all/",
                {
                    "products": [{"kingdeeCode": "P-NEW", "name": "新产品"}],
                    "certificates": [
                        {
                            "id": "CERT-BAD",
                            "type": "检测报告",
                            "previewUrl": "data:video/mp4;base64,AAAA",
                            "previewFileName": "bad.mp4",
                            "previewFileType": "video/mp4",
                        }
                    ],
                },
            )
        )

        self.assertEqual(response.status_code, 400)
        self.assertTrue(ProductArchiveProduct.objects.filter(kingdee_code="P-KEEP").exists())
        self.assertFalse(ProductArchiveProduct.objects.filter(kingdee_code="P-NEW").exists())

    def test_product_field_permission_union_prefers_edit(self):
        employee = Employee.objects.create(user_id="U-001", name="用户1")
        ProductArchiveFieldPermissionGroup.objects.create(
            name="部门只读",
            scopes={"departments": [{"id": "1001", "name": "产品部"}]},
            field_permissions={
                "name": "readonly",
                "priceInfo.a0Auto": "edit",
                "priceInfo.a1Approved": "hidden",
                "productCreateDelete": "hidden",
                "parameterInfo": "readonly",
                "certificateInfo": "hidden",
            },
        )
        ProductArchiveFieldPermissionGroup.objects.create(
            name="人员编辑",
            scopes={"employees": [{"id": employee.user_id, "name": employee.name}]},
            field_permissions={
                "name": "edit",
                "productCreateDelete": "edit",
                "certificateInfo": "edit",
            },
        )

        request = self.authed_get("/api/product-archive/product-field-permissions/", "U-001")
        request.auth_department_ids = {"1001"}
        data = self.response_json(views.product_field_permissions(request))
        self.assertEqual(data["effective"]["name"], "edit")
        self.assertEqual(data["effective"]["priceInfo.a0Auto"], "readonly")
        self.assertEqual(data["effective"]["priceInfo.a1Approved"], "hidden")
        self.assertEqual(data["effective"]["productCreateDelete"], "edit")
        self.assertEqual(data["effective"]["parameterInfo"], "readonly")
        self.assertEqual(data["effective"]["certificateInfo"], "edit")

    def test_legacy_parameter_field_permissions_merge_to_parameter_info(self):
        employee = Employee.objects.create(user_id="U-PARAM", name="参数用户")
        ProductArchiveFieldPermissionGroup.objects.create(
            name="旧参数权限",
            scopes={"employees": [{"id": employee.user_id, "name": employee.name}]},
            field_permissions={"parameter.scheme": "readonly", "parameter.tender": "edit", "parameter.bid": "hidden"},
        )

        request = self.authed_get("/api/product-archive/product-field-permissions/", employee.user_id)
        data = self.response_json(views.product_field_permissions(request))
        self.assertEqual(data["effective"]["parameterInfo"], "edit")

    def test_legacy_category_field_permissions_merge_to_category_info(self):
        employee = Employee.objects.create(user_id="U-CATEGORY", name="分类用户")
        ProductArchiveFieldPermissionGroup.objects.create(
            name="旧分类权限",
            scopes={"employees": [{"id": employee.user_id, "name": employee.name}]},
            field_permissions={"productDomain": "readonly", "levelTwo": "edit", "category": "hidden"},
        )

        request = self.authed_get("/api/product-archive/product-field-permissions/", employee.user_id)
        data = self.response_json(views.product_field_permissions(request))
        self.assertEqual(data["effective"]["categoryInfo"], "edit")

    def test_category_info_hidden_removes_all_category_payload_fields(self):
        employee = Employee.objects.create(user_id="U-CATEGORY-HIDDEN", name="分类隐藏用户")
        ProductArchiveFieldPermissionGroup.objects.create(
            name="分类隐藏",
            scopes={"employees": [{"id": employee.user_id, "name": employee.name}]},
            field_permissions={"categoryInfo": "hidden", "name": "edit"},
        )
        views.upsert_product({
            "kingdeeCode": "P-CATEGORY",
            "name": "分类产品",
            "productDomain": "自制设备",
            "levelTwo": "显示设备",
            "category": "交互书写",
        })

        product_id = ProductArchiveProduct.objects.get(kingdee_code="P-CATEGORY").pk
        response = views.product_detail(self.authed_get(f"/api/product-archive/products/{product_id}/", employee.user_id), product_id)
        data = self.response_json(response)
        self.assertNotIn("productDomain", data["item"])
        self.assertNotIn("levelTwo", data["item"])
        self.assertNotIn("category", data["item"])

    def test_product_archive_system_admin_group_grants_manage_and_edit(self):
        employee = Employee.objects.create(user_id="U-SYS", name="固定管理员")
        ProductArchiveFieldPermissionGroup.objects.create(
            name="系统管理员",
            scopes={"employees": [{"id": employee.user_id, "name": employee.name}]},
            field_permissions={},
        )

        request = self.authed_get("/api/product-archive/product-field-permissions/", employee.user_id)
        data = self.response_json(views.product_field_permissions(request))
        self.assertTrue(data["canManage"])
        self.assertEqual(data["effective"]["name"], "edit")
        self.assertEqual(data["effective"]["productCreateDelete"], "edit")
        self.assertEqual(data["effective"]["priceInfo.a0Auto"], "readonly")
        self.assertEqual(data["effective"]["parameterInfo"], "edit")
        self.assertEqual(data["effective"]["certificateInfo"], "edit")

    def test_category_tree_save_requires_admin_or_system_admin_group(self):
        employee = Employee.objects.create(user_id="U-CAT-NORMAL", name="普通用户")
        denied_response = views.categories(self.authed_json_request(
            "put",
            "/api/product-archive/categories/",
            employee.user_id,
            {"items": [{"id": "PC-1", "name": "自制设备", "children": []}]},
        ))
        self.assertEqual(denied_response.status_code, 403)

        admin_employee = Employee.objects.create(user_id="U-CAT-SYS", name="白名单管理员")
        ProductArchiveFieldPermissionGroup.objects.create(
            name="系统管理员",
            scopes={"employees": [{"id": admin_employee.user_id, "name": admin_employee.name}]},
            field_permissions={},
        )
        response = views.categories(self.authed_json_request(
            "put",
            "/api/product-archive/categories/",
            admin_employee.user_id,
            {"items": [{"id": "PC-2", "name": "合作设备", "children": []}]},
        ))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(ProductArchiveCategoryTree.objects.filter(key="default").exists())

    def test_replace_all_category_changes_require_admin_or_system_admin_group(self):
        ProductArchiveCategoryTree.objects.create(key="default", items=[{"id": "PC-0", "name": "原分类", "children": []}])
        employee = Employee.objects.create(user_id="U-REPLACE-CAT", name="普通编辑")
        denied_response = views.replace_all(self.authed_json_request(
            "post",
            "/api/product-archive/replace-all/",
            employee.user_id,
            {"products": [], "parameters": [], "certificates": [], "history": [], "categories": [{"id": "PC-1", "name": "新分类", "children": []}]},
        ))
        self.assertEqual(denied_response.status_code, 403)

        admin_employee = Employee.objects.create(user_id="U-REPLACE-SYS", name="白名单管理员")
        ProductArchiveFieldPermissionGroup.objects.create(
            name="系统管理员",
            scopes={"employees": [{"id": admin_employee.user_id, "name": admin_employee.name}]},
            field_permissions={},
        )
        response = views.replace_all(self.authed_json_request(
            "post",
            "/api/product-archive/replace-all/",
            admin_employee.user_id,
            {"products": [], "parameters": [], "certificates": [], "history": [], "categories": [{"id": "PC-2", "name": "白名单分类", "children": []}]},
        ))
        self.assertEqual(response.status_code, 200)

    def test_product_hidden_field_is_not_serialized_and_readonly_is_preserved(self):
        ProductArchiveCategoryTree.objects.create(
            key="default",
            items=[{"id": "PC-HIDDEN", "name": "自制设备", "children": []}],
        )
        employee = Employee.objects.create(user_id="U-002", name="用户2")
        ProductArchiveFieldPermissionGroup.objects.create(
            name="成员权限",
            scopes={"employees": [{"id": "U-002", "name": "用户2"}]},
            field_permissions={"name": "readonly", "priceInfo.a1Approved": "hidden", "model": "edit"},
        )
        views.upsert_product({
            "kingdeeCode": "P-001",
            "name": "原名称",
            "model": "M1",
            "productDomain": "自制设备",
            "priceInfo": {"a1Approved": 100},
        })

        product_id = ProductArchiveProduct.objects.get(kingdee_code="P-001").pk
        get_response = views.product_detail(self.authed_get(f"/api/product-archive/products/{product_id}/", "U-002"), product_id)
        get_data = self.response_json(get_response)
        self.assertEqual(get_data["item"]["name"], "原名称")
        self.assertNotIn("a1Approved", get_data["item"].get("priceInfo", {}))

        put_response = views.product_detail(
            self.authed_json_request(
                "put",
                f"/api/product-archive/products/{product_id}/",
                "U-002",
                {"kingdeeCode": "P-001", "name": "新名称", "model": "M2", "productDomain": "自制设备", "priceInfo": {"a1Approved": 999}},
            ),
            product_id,
        )
        put_data = self.response_json(put_response)
        saved = ProductArchiveProduct.objects.get(kingdee_code="P-001")
        self.assertEqual(saved.name, "原名称")
        self.assertEqual(saved.model, "M2")
        self.assertEqual(saved.payload["priceInfo"]["a1Approved"], 100)
        self.assertEqual(put_data["item"]["name"], "原名称")
        self.assertNotIn("a1Approved", put_data["item"].get("priceInfo", {}))

    def test_product_field_permission_settings_save_custom_fields(self):
        request = self.json_request(
            "put",
            "/api/product-archive/product-field-permissions/",
            {
                "fields": [
                    {"key": "customWarranty", "label": "质保周期", "type": "text", "isSystem": False, "sortOrder": 1001},
                ],
                "groups": [
                    {
                        "name": views.PRODUCT_ARCHIVE_SYSTEM_ADMIN_GROUP_NAME,
                        "enabled": True,
                        "scopes": {},
                        "fieldPermissions": {},
                    },
                    {
                        "name": "测试组",
                        "enabled": True,
                        "scopes": {},
                        "fieldPermissions": {"customFields.customWarranty": "readonly", "priceInfo.a0Auto": "edit"},
                    }
                ],
            },
        )
        response = views.product_field_permissions(request)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(ProductArchiveFieldDefinition.objects.filter(key="customFields.customWarranty", enabled=True).exists())
        group = ProductArchiveFieldPermissionGroup.objects.get(name="测试组")
        self.assertEqual(group.field_permissions["priceInfo.a0Auto"], "readonly")
        saved_payload_group = next(
            item for item in self.response_json(response)["groups"]
            if item["name"] == "测试组"
        )
        self.assertEqual(saved_payload_group["fieldPermissions"]["priceInfo.a0Auto"], "readonly")
