import io
import json
import sys
import types
import zipfile
from datetime import datetime
from decimal import Decimal
from urllib.parse import quote
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone

from . import views
from .models import (
    ProductArchiveBaseBomMaterial,
    ProductArchiveBomGroup,
    ProductArchiveBomPermission,
    ProductArchiveFieldPermissionGroup,
    ProductArchiveProduct,
    ProductArchiveProductBomCombination,
    ProductArchiveStandardBom,
    ProductArchiveStandardBomNode,
)
from .test_support import AdminRequestFactory, set_business_identity


class ProductArchiveBaseBomTests(TestCase):
    def setUp(self):
        self.factory = AdminRequestFactory()

    @staticmethod
    def response_json(response):
        return json.loads(response.content.decode("utf-8"))

    def json_request(self, method, path, payload=None):
        request_method = getattr(self.factory, method.lower())
        return request_method(
            path,
            data=json.dumps(payload or {}, ensure_ascii=False),
            content_type="application/json",
        )

    @staticmethod
    def standard_bom_import_xlsx(entries, headers=None):
        labels = list(headers or views.STANDARD_BOM_IMPORT_LABELS)
        rows = [labels]
        rows.extend([[entry.get(label, "") for label in labels] for entry in entries])
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as package:
            package.writestr("[Content_Types].xml", (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                '<Default Extension="xml" ContentType="application/xml"/>'
                '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                '</Types>'
            ))
            package.writestr("_rels/.rels", (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
                '</Relationships>'
            ))
            package.writestr("xl/workbook.xml", (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                '<sheets><sheet name="标准BOM" sheetId="1" r:id="rId1"/></sheets>'
                '</workbook>'
            ))
            package.writestr("xl/_rels/workbook.xml.rels", (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
                '</Relationships>'
            ))
            package.writestr("xl/worksheets/sheet1.xml", views.xlsx_sheet_xml(rows))
        return buffer.getvalue()

    def standard_bom_import_request(self, product, entries, *, action="preview", headers=None, **extra):
        upload = SimpleUploadedFile(
            "标准BOM结构.xlsx",
            self.standard_bom_import_xlsx(entries, headers=headers),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        return self.factory.post(
            "/api/product-archive/standard-bom/import/",
            {"productId": product.pk, "file": upload, "action": action, **extra},
        )

    def test_standard_bom_write_and_import_require_product_id(self):
        for method in ("post", "patch", "put"):
            with self.subTest(endpoint="standard-bom", method=method.upper()):
                response = views.standard_bom(self.json_request(
                    method,
                    "/api/product-archive/standard-bom/",
                    {},
                ))
                self.assertEqual(response.status_code, 400)
                self.assertEqual(self.response_json(response)["message"], "productId 必填")

        import_response = views.standard_bom_import(self.factory.post(
            "/api/product-archive/standard-bom/import/",
            {},
        ))
        self.assertEqual(import_response.status_code, 400)
        self.assertEqual(self.response_json(import_response)["message"], "productId 必填")

    def test_create_list_and_server_owned_creator_fields(self):
        response = views.base_bom_materials(self.json_request(
            "post",
            "/api/product-archive/base-bom/",
            {
                "materialCode": " bom-001 ",
                "materialName": "控制主板",
                "materialSpec": "V2.0",
                "materialCategory": "零件",
                "supplyType": "外购",
                "subjectLevelOne": "组件",
                "subjectLevelTwo": "外购组件",
                "subjectLevelThree": "电子设备",
                "materialStatus": "废弃",
                "newMaterialCode": "new-bom-001",
                "materialFullName": "控制主板全称",
                "materialShortName": "主板",
                "materialMaterial": "FR-4",
                "netWeight": "1.25",
                "grossWeight": "1.5",
                "timedWorkHours": "0.5",
                "timedWorkPrice": "25.00",
                "pieceWorkHours": "0.25",
                "pieceWorkPrice": "18.50",
                "remark": "用于基础控制盒",
                "createdBy": "伪造人员",
            },
        ))
        payload = self.response_json(response)

        self.assertEqual(response.status_code, 201)
        self.assertEqual(payload["item"]["materialCode"], "BOM-001")
        self.assertEqual(payload["item"]["materialCategory"], "零件")
        self.assertEqual(payload["item"]["supplyType"], "外购")
        self.assertEqual(payload["item"]["subjectLevelOne"], "组件")
        self.assertEqual(payload["item"]["subjectLevelTwo"], "外购组件")
        self.assertEqual(payload["item"]["subjectLevelThree"], "电子设备")
        self.assertEqual(payload["item"]["materialStatus"], "启用")
        self.assertFalse(payload["item"]["deleted"])
        self.assertEqual(payload["item"]["newMaterialCode"], "NEW-BOM-001")
        self.assertEqual(payload["item"]["materialFullName"], "控制主板全称")
        self.assertEqual(payload["item"]["materialShortName"], "主板")
        self.assertEqual(payload["item"]["materialMaterial"], "FR-4")
        self.assertEqual(payload["item"]["netWeight"], "1.25")
        self.assertEqual(payload["item"]["timedWorkPrice"], "25")
        self.assertEqual(payload["item"]["pieceWorkPrice"], "18.5")
        self.assertNotIn("weightKg", payload["item"])
        self.assertNotIn("volumeM3", payload["item"])
        self.assertEqual(payload["item"]["remark"], "用于基础控制盒")
        self.assertEqual(payload["item"]["createdBy"], "测试系统管理员")
        self.assertEqual(payload["item"]["updatedBy"], "测试系统管理员")
        self.assertTrue(payload["item"]["createdAt"])
        self.assertTrue(payload["item"]["updatedAt"])

        list_response = views.base_bom_materials(self.factory.get(
            "/api/product-archive/base-bom/",
            {"page": 1, "pageSize": 20, "materialName": "主板"},
        ))
        list_payload = self.response_json(list_response)
        self.assertEqual(list_response.status_code, 200)
        self.assertEqual(list_payload["total"], 1)
        self.assertEqual(list_payload["items"][0]["materialSpec"], "V2.0")
        self.assertEqual(list_payload["items"][0]["materialCategory"], "零件")
        self.assertEqual(list_payload["items"][0]["supplyType"], "外购")
        self.assertEqual(list_payload["items"][0]["remark"], "用于基础控制盒")

        combined_filter_response = views.base_bom_materials(self.factory.get(
            "/api/product-archive/base-bom/",
            {"page": 1, "pageSize": 20, "materialText": "V2.0"},
        ))
        self.assertEqual(combined_filter_response.status_code, 200)
        self.assertEqual(self.response_json(combined_filter_response)["total"], 1)

        filtered_response = views.base_bom_materials(self.factory.get(
            "/api/product-archive/base-bom/",
            {"materialCategory": "零件", "supplyType": "外购", "materialStatus": "启用"},
        ))
        self.assertEqual(self.response_json(filtered_response)["total"], 1)

    def test_gross_weight_defaults_from_net_weight_and_net_changes_reset_it(self):
        self.assertEqual(
            views.default_base_bom_gross_weight(Decimal("0.000005")),
            Decimal("0.000007"),
        )

        response = views.base_bom_materials(self.json_request(
            "post",
            "/api/product-archive/base-bom/",
            {
                "materialCode": "BOM-WEIGHT-DEFAULT",
                "materialName": "自动毛重物料",
                "netWeight": "1.234567",
            },
        ))
        payload = self.response_json(response)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(payload["item"]["netWeight"], "1.234567")
        self.assertEqual(payload["item"]["grossWeight"], "1.604937")
        item = ProductArchiveBaseBomMaterial.objects.get(material_code="BOM-WEIGHT-DEFAULT")

        changed = views.base_bom_material_detail(self.json_request(
            "patch",
            f"/api/product-archive/base-bom/{item.pk}/",
            {
                "revision": item.updated_at.isoformat(),
                "netWeight": "2",
                "grossWeight": "1.604937",
            },
        ), item.pk)
        changed_payload = self.response_json(changed)
        self.assertEqual(changed.status_code, 200)
        self.assertEqual(changed_payload["item"]["grossWeight"], "2.6")
        item.refresh_from_db()

        manually_changed = views.base_bom_material_detail(self.json_request(
            "patch",
            f"/api/product-archive/base-bom/{item.pk}/",
            {
                "revision": item.updated_at.isoformat(),
                "grossWeight": "3.125",
            },
        ), item.pk)
        self.assertEqual(manually_changed.status_code, 200)
        self.assertEqual(self.response_json(manually_changed)["item"]["grossWeight"], "3.125")
        item.refresh_from_db()

        changed_with_manual_override = views.base_bom_material_detail(self.json_request(
            "patch",
            f"/api/product-archive/base-bom/{item.pk}/",
            {
                "revision": item.updated_at.isoformat(),
                "netWeight": "3",
                "grossWeight": "4.2",
            },
        ), item.pk)
        self.assertEqual(changed_with_manual_override.status_code, 200)
        self.assertEqual(self.response_json(changed_with_manual_override)["item"]["grossWeight"], "4.2")
        item.refresh_from_db()

        same_net = views.base_bom_material_detail(self.json_request(
            "patch",
            f"/api/product-archive/base-bom/{item.pk}/",
            {
                "revision": item.updated_at.isoformat(),
                "netWeight": "3.000000",
            },
        ), item.pk)
        self.assertEqual(same_net.status_code, 200)
        self.assertEqual(self.response_json(same_net)["item"]["grossWeight"], "4.2")

    def test_create_allows_blank_optional_classification(self):
        response = views.base_bom_materials(self.json_request(
            "post",
            "/api/product-archive/base-bom/",
            {
                "materialCode": "bom-blank",
                "materialName": "未分类物料",
                "materialCategory": "",
                "supplyType": "",
            },
        ))
        payload = self.response_json(response)

        self.assertEqual(response.status_code, 201)
        self.assertEqual(payload["item"]["materialCategory"], "")
        self.assertEqual(payload["item"]["supplyType"], "")
        self.assertEqual(payload["item"]["materialStatus"], "启用")

    def test_create_accepts_new_choices_and_rejects_removed_choices(self):
        for index, material_category in enumerate(("组件", "零件", "原材料"), start=1):
            response = views.base_bom_materials(self.json_request(
                "post",
                "/api/product-archive/base-bom/",
                {
                    "materialCode": f"BOM-CHOICE-{index}",
                    "materialName": f"选项物料{index}",
                    "materialCategory": material_category,
                    "supplyType": "委外",
                },
            ))
            self.assertEqual(response.status_code, 201)
            self.assertEqual(self.response_json(response)["item"]["materialCategory"], material_category)
            self.assertEqual(self.response_json(response)["item"]["supplyType"], "委外")

        removed_category = views.base_bom_materials(self.json_request(
            "post",
            "/api/product-archive/base-bom/",
            {
                "materialCode": "BOM-OLD-CATEGORY",
                "materialName": "旧分类物料",
                "materialCategory": "标准件",
            },
        ))
        self.assertEqual(removed_category.status_code, 400)

        removed_supply_type = views.base_bom_materials(self.json_request(
            "post",
            "/api/product-archive/base-bom/",
            {
                "materialCode": "BOM-OLD-SUPPLY",
                "materialName": "旧来源物料",
                "supplyType": "委外加工",
            },
        ))
        self.assertEqual(removed_supply_type.status_code, 400)

    def test_standard_bom_node_type_inference_uses_new_material_categories(self):
        cases = (
            ("组件", "外购", ProductArchiveStandardBomNode.NODE_COMPONENT),
            ("原材料", "外购", ProductArchiveStandardBomNode.NODE_MATERIAL),
            ("零件", "外购", ProductArchiveStandardBomNode.NODE_PURCHASED),
            ("零件", "自制", ProductArchiveStandardBomNode.NODE_PART),
            ("", "委外", ProductArchiveStandardBomNode.NODE_PART),
        )
        for material_category, supply_type, expected in cases:
            material = ProductArchiveBaseBomMaterial(
                material_code="INFERENCE-ONLY",
                material_name="类型推断物料",
                material_category=material_category,
                supply_type=supply_type,
            )
            self.assertEqual(views.infer_standard_bom_node_type(material), expected)

    def test_product_detail_bom_rows_are_aggregated_from_standard_bom(self):
        product = ProductArchiveProduct.objects.create(
            kingdee_code="P-BOM-001",
            name="产品一",
            product_domain="自制设备",
        )
        component = ProductArchiveBaseBomMaterial.objects.create(
            material_code="BOM-COMPONENT",
            material_name="组件",
            material_category="组件",
        )
        material = ProductArchiveBaseBomMaterial.objects.create(
            material_code="BOM-A",
            material_name="物料A",
        )
        bom = ProductArchiveStandardBom.objects.create(product=product)
        parent = ProductArchiveStandardBomNode.objects.create(
            bom=bom,
            material=component,
            node_type=ProductArchiveStandardBomNode.NODE_COMPONENT,
            quantity="2",
            sort_order=1,
        )
        ProductArchiveStandardBomNode.objects.create(
            bom=bom,
            parent=parent,
            material=material,
            node_type=ProductArchiveStandardBomNode.NODE_PART,
            quantity="3",
            sort_order=1,
        )
        ProductArchiveStandardBomNode.objects.create(
            bom=bom,
            material=material,
            node_type=ProductArchiveStandardBomNode.NODE_PART,
            quantity="1",
            sort_order=2,
        )

        response = views.product_detail(
            self.factory.get(f"/api/product-archive/products/{product.pk}/"),
            product.pk,
        )
        payload = self.response_json(response)["item"]

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(payload["bomRows"]), 1)
        self.assertEqual(payload["bomRows"][0]["id"], material.pk)
        self.assertEqual(payload["bomRows"][0]["materialId"], material.pk)
        self.assertEqual(payload["bomRows"][0]["materialCode"], "BOM-A")
        self.assertEqual(payload["bomRows"][0]["quantity"], "7")
        self.assertNotIn("bindingId", payload["bomRows"][0])

    def test_legacy_product_bom_write_interfaces_are_disabled(self):
        binding_response = views.product_bom_bindings(self.json_request(
            "post",
            "/api/product-archive/product-bom-bindings/",
            {"productId": 1, "materialIds": [1]},
        ))
        import_response = views.base_bom_import(self.factory.post(
            "/api/product-archive/base-bom/import/",
            {},
        ))

        self.assertEqual(binding_response.status_code, 409)
        self.assertEqual(import_response.status_code, 409)
        self.assertEqual(
            self.response_json(binding_response)["code"],
            "PRODUCT_BOM_IS_SINGLE_SOURCE",
        )
        self.assertEqual(
            self.response_json(import_response)["code"],
            "PRODUCT_BOM_IS_SINGLE_SOURCE",
        )

    def test_product_bom_combination_uses_standard_bom_materials_and_quantity(self):
        product = ProductArchiveProduct.objects.create(
            kingdee_code="P-BOM-COMBO",
            name="组合产品",
            product_domain="自制设备",
        )
        material = ProductArchiveBaseBomMaterial.objects.create(
            material_code="BOM-COMBO-A",
            material_name="组合物料A",
        )
        outsider = ProductArchiveBaseBomMaterial.objects.create(
            material_code="BOM-OUTSIDE",
            material_name="非当前产品物料",
        )
        bom = ProductArchiveStandardBom.objects.create(product=product)
        node = ProductArchiveStandardBomNode.objects.create(
            bom=bom,
            material=material,
            quantity="3",
            sort_order=1,
        )
        bom_group = ProductArchiveBomGroup.objects.create(name="研发BOM")

        response = views.product_bom_combinations(self.json_request(
            "post",
            "/api/product-archive/product-bom-combinations/",
            {
                "productId": product.pk,
                "productRevision": product.updated_at.isoformat(),
                "bomGroupId": bom_group.pk,
                "name": "组合一",
                "items": [{"materialId": material.pk, "quantity": "5"}],
            },
        ))
        payload = self.response_json(response)

        self.assertEqual(response.status_code, 201)
        combo = payload["product"]["bomCombinationRows"][0]
        self.assertEqual(combo["items"][0]["materialId"], material.pk)
        self.assertNotIn("bindingId", combo["items"][0])
        self.assertEqual(combo["quantityWarnings"][0]["availableQuantity"], "3")
        self.assertEqual(combo["quantityWarnings"][0]["shortageQuantity"], "2")

        product.refresh_from_db()
        rejected = views.product_bom_combinations(self.json_request(
            "post",
            "/api/product-archive/product-bom-combinations/",
            {
                "productId": product.pk,
                "productRevision": product.updated_at.isoformat(),
                "bomGroupId": bom_group.pk,
                "name": "越界组合",
                "items": [{"materialId": outsider.pk, "quantity": "1"}],
            },
        ))
        self.assertEqual(rejected.status_code, 400)
        self.assertIn("必须来自当前产品BOM", self.response_json(rejected)["message"])

        node.quantity = Decimal("4")
        node.save(update_fields=["quantity", "updated_at"])
        product.save(update_fields=["updated_at"])
        refreshed = views.product_detail(
            self.factory.get(f"/api/product-archive/products/{product.pk}/"),
            product.pk,
        )
        refreshed_combo = self.response_json(refreshed)["item"]["bomCombinationRows"][0]
        self.assertEqual(self.response_json(refreshed)["item"]["bomRows"][0]["quantity"], "4")
        self.assertEqual(refreshed_combo["quantityWarnings"][0]["availableQuantity"], "4")
        self.assertEqual(refreshed_combo["quantityWarnings"][0]["shortageQuantity"], "1")

    def test_bom_combination_scope_follows_bom_group(self):
        product = ProductArchiveProduct.objects.create(
            kingdee_code="P-BOM-GROUP-COMBO",
            name="部门组合产品",
            product_domain="自制设备",
        )
        material = ProductArchiveBaseBomMaterial.objects.create(
            material_code="BOM-GROUP-A",
            material_name="部门组合物料",
        )
        bom = ProductArchiveStandardBom.objects.create(product=product)
        ProductArchiveStandardBomNode.objects.create(
            bom=bom,
            material=material,
            quantity="3",
        )
        group_a = ProductArchiveBomGroup.objects.create(
            name="一部",
            scopes={"employees": [{"id": "U-A", "name": "一部用户"}]},
        )
        group_b = ProductArchiveBomGroup.objects.create(
            name="二部",
            scopes={"employees": [{"id": "U-B", "name": "二部用户"}]},
            sort_order=1,
        )
        ProductArchiveFieldPermissionGroup.objects.create(
            name="产品普通权限",
            enabled=True,
            scopes={"employees": [{"id": "U-A"}, {"id": "U-B"}]},
            field_permissions={"name": "readonly"},
        )
        ProductArchiveBomPermission.objects.create(
            key="default",
            viewer_scopes={"employees": [{"id": "U-A", "name": "一部用户"}]},
        )

        request = self.json_request(
            "post",
            "/api/product-archive/product-bom-combinations/",
            {
                "productId": product.pk,
                "productRevision": product.updated_at.isoformat(),
                "bomGroupId": group_a.pk,
                "name": "一部组合",
                "items": [{"materialId": material.pk, "quantity": "1"}],
            },
        )
        set_business_identity(request, "U-A")
        response = views.product_bom_combinations(request)
        self.assertEqual(response.status_code, 201)
        product.refresh_from_db()

        admin_response = views.product_bom_combinations(self.json_request(
            "post",
            "/api/product-archive/product-bom-combinations/",
            {
                "productId": product.pk,
                "productRevision": product.updated_at.isoformat(),
                "bomGroupId": group_b.pk,
                "name": "二部组合",
                "items": [{"materialId": material.pk, "quantity": "1"}],
            },
        ))
        self.assertEqual(admin_response.status_code, 201)

        detail_request = self.factory.get(f"/api/product-archive/products/{product.pk}/")
        set_business_identity(detail_request, "U-A")
        detail_payload = self.response_json(views.product_detail(detail_request, product.pk))
        self.assertEqual(
            [row["bomGroupName"] for row in detail_payload["item"]["bomCombinationRows"]],
            ["一部"],
        )

        product.refresh_from_db()
        denied_request = self.json_request(
            "post",
            "/api/product-archive/product-bom-combinations/",
            {
                "productId": product.pk,
                "productRevision": product.updated_at.isoformat(),
                "bomGroupId": group_b.pk,
                "name": "越权组合",
                "items": [{"materialId": material.pk, "quantity": "1"}],
            },
        )
        set_business_identity(denied_request, "U-A")
        self.assertEqual(views.product_bom_combinations(denied_request).status_code, 403)

    def test_base_bom_detail_uses_standard_bom_for_related_products(self):
        initial_product = ProductArchiveProduct.objects.create(
            kingdee_code="P-BOM-NEW",
            name="首次关联产品",
            product_domain="自制设备",
        )
        borrowed_product = ProductArchiveProduct.objects.create(
            kingdee_code="P-BOM-BORROW",
            name="借用产品",
            product_domain="自制设备",
        )
        material = ProductArchiveBaseBomMaterial.objects.create(
            material_code="BOM-SHARED",
            material_name="共用物料",
        )
        first_bom = ProductArchiveStandardBom.objects.create(product=initial_product)
        second_bom = ProductArchiveStandardBom.objects.create(product=borrowed_product)
        ProductArchiveStandardBomNode.objects.create(bom=first_bom, material=material)
        ProductArchiveStandardBomNode.objects.create(bom=second_bom, material=material)

        response = views.base_bom_material_detail(
            self.factory.get(f"/api/product-archive/base-bom/{material.pk}/"),
            material.pk,
        )
        related_products = self.response_json(response)["item"]["relatedProducts"]

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [item["productId"] for item in related_products],
            [initial_product.pk, borrowed_product.pk],
        )
        self.assertEqual([item["relationType"] for item in related_products], ["新增件", "借用件"])
        self.assertNotIn("bindingId", related_products[0])

    def test_base_bom_import_template_is_excel_with_option_sheet(self):
        response = views.base_bom_import_template(self.factory.get("/api/product-archive/base-bom/import-template/"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response["Content-Type"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        self.assertIn("base-bom-import-template.xlsx", response["Content-Disposition"])
        self.assertEqual(response["Cache-Control"], "no-store")
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        with zipfile.ZipFile(io.BytesIO(response.content)) as package:
            sheet1 = package.read("xl/worksheets/sheet1.xml").decode("utf-8")
            sheet2 = package.read("xl/worksheets/sheet2.xml").decode("utf-8")

        self.assertIn("物料代码", sheet1)
        self.assertNotIn("启用状态", sheet1)
        self.assertIn("数量", sheet1)
        self.assertIn("dataValidations", sheet1)
        self.assertIn("组件", sheet2)
        self.assertIn("零件", sheet2)
        self.assertIn("原材料", sheet2)
        self.assertIn("自制", sheet2)
        self.assertIn("外购", sheet2)
        self.assertIn("委外", sheet2)
        self.assertNotIn("委外加工", sheet2)
        self.assertNotIn("启用状态", sheet2)
        self.assertNotIn("废弃", sheet2)

    def test_standard_bom_import_template_contains_all_product_bom_fields_and_options(self):
        response = views.standard_bom_import_template(
            self.factory.get("/api/product-archive/standard-bom/import-template/")
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("standard-bom-import-template.xlsx", response["Content-Disposition"])
        raw_rows = views.base_bom_import_row_values_from_xlsx(SimpleUploadedFile(
            "标准BOM导入模板.xlsx",
            response.content,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ))
        self.assertEqual(raw_rows[0], list(views.STANDARD_BOM_IMPORT_TEMPLATE_LABELS))
        self.assertEqual(len(raw_rows[0]), 24)
        self.assertTrue(set(views.STANDARD_BOM_IMPORT_LABELS).issubset(raw_rows[0]))
        self.assertIn("层次", raw_rows[0])
        self.assertIn("物料名称", raw_rows[0])
        self.assertIn("物料规格", raw_rows[0])
        self.assertIn("一级科目", raw_rows[0])
        self.assertIn("二级科目", raw_rows[0])
        self.assertIn("三级科目", raw_rows[0])
        self.assertIn("备注", raw_rows[0])
        self.assertIn("合计数量", raw_rows[0])
        self.assertIn("净重", raw_rows[0])
        self.assertIn("毛重", raw_rows[0])
        self.assertNotIn("单件体积", raw_rows[0])
        self.assertNotIn("成品体积（含包装）", raw_rows[0])
        self.assertIn("计时工时（时）", raw_rows[0])
        self.assertIn("计件工价（元）", raw_rows[0])
        from openpyxl import load_workbook

        workbook = load_workbook(io.BytesIO(response.content))
        self.assertEqual(workbook.sheetnames, ["产品BOM模板", "填写说明"])
        worksheet = workbook["产品BOM模板"]
        self.assertEqual(worksheet.freeze_panes, "A2")
        self.assertNotIn("B", worksheet.column_dimensions)
        self.assertIsNone(worksheet.row_dimensions[1].height)
        self.assertEqual(len(worksheet.data_validations.dataValidation), 2)
        with zipfile.ZipFile(io.BytesIO(response.content)) as package:
            workbook_xml = package.read("xl/workbook.xml").decode("utf-8")
            sheet2 = package.read("xl/worksheets/sheet2.xml").decode("utf-8")
            sheet1 = package.read("xl/worksheets/sheet1.xml").decode("utf-8")
        self.assertIn('<sheet name="产品BOM模板"', workbook_xml)
        self.assertIn('<sheet name="填写说明"', workbook_xml)
        self.assertIn("ProductBomMaterialCategories", workbook_xml)
        self.assertIn("ProductBomSupplyTypes", workbook_xml)
        self.assertIn("=ProductBomMaterialCategories", sheet1)
        self.assertIn("=ProductBomSupplyTypes", sheet1)
        self.assertIn("dataValidations", sheet1)
        self.assertNotIn("tableParts", sheet1)
        self.assertIn("钣金下料", sheet2)
        self.assertIn("钣金喷塑", sheet2)
        self.assertIn("净重", sheet2)

        template_row = {label: "" for label in raw_rows[0]}
        template_row.update({
            "层次": ".1",
            "物料名称": "模板物料",
            "物料代码": "TEMPLATE-001",
            "物料规格": "T-V1",
            "物料分类": "组件",
            "来源类型": "自制",
            "单位": "件",
            "基本数量": "1",
            "车间工艺": "装配",
            "净重": "1.25",
            "备注": "模板可直接导入",
        })
        worksheet.append([template_row[label] for label in raw_rows[0]])
        filled_template = io.BytesIO()
        workbook.save(filled_template)
        parsed_rows = views.standard_bom_import_rows_from_upload(SimpleUploadedFile(
            "填写后的产品BOM导入模板.xlsx",
            filled_template.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ))
        self.assertEqual(len(parsed_rows), 1)
        self.assertEqual(parsed_rows[0]["material_code"], "TEMPLATE-001")
        self.assertEqual(parsed_rows[0]["net_weight"], Decimal("1.250000"))
        self.assertFalse(parsed_rows[0]["errors"])
        self.assertIn("计件工价（元）", sheet2)

    def test_xls_import_handles_ragged_rows(self):
        class FakeCell:
            def __init__(self, value):
                self.ctype = 1 if value else 0
                self.value = value

        class FakeWorksheet:
            rows = [["物料代码", "物料名称"], ["M-001"]]
            nrows = len(rows)
            ncols = 2

            def row_len(self, row_index):
                return len(self.rows[row_index])

            def cell(self, row_index, column_index):
                return FakeCell(self.rows[row_index][column_index])

        class FakeWorkbook:
            nsheets = 1

            @staticmethod
            def sheet_by_index(_index):
                return FakeWorksheet()

        fake_xlrd = types.ModuleType("xlrd")
        fake_xlrd.XL_CELL_EMPTY = 0
        fake_xlrd.XL_CELL_TEXT = 1
        fake_xlrd.XL_CELL_NUMBER = 2
        fake_xlrd.XL_CELL_DATE = 3
        fake_xlrd.XL_CELL_BOOLEAN = 4
        fake_xlrd.XL_CELL_ERROR = 5
        fake_xlrd.XL_CELL_BLANK = 6
        fake_xlrd.open_workbook = lambda **_kwargs: FakeWorkbook()
        fake_xlrd.__path__ = []
        fake_biffh = types.ModuleType("xlrd.biffh")
        fake_biffh.XLRDError = type("XLRDError", (Exception,), {})

        with patch.dict(sys.modules, {"xlrd": fake_xlrd, "xlrd.biffh": fake_biffh}):
            rows = views.base_bom_import_row_values_from_xls(SimpleUploadedFile(
                "短行.xls",
                b"legacy-xls",
                content_type="application/vnd.ms-excel",
            ))

        self.assertEqual(rows, [["物料代码", "物料名称"], ["M-001"]])

    def test_duplicate_code_and_stale_revision_are_rejected(self):
        first = ProductArchiveBaseBomMaterial.objects.create(
            material_code="BOM-001",
            material_name="物料一",
        )
        duplicate = views.base_bom_materials(self.json_request(
            "post",
            "/api/product-archive/base-bom/",
            {"materialCode": "bom-001", "materialName": "重复物料"},
        ))
        self.assertEqual(duplicate.status_code, 409)

        stale_revision = first.updated_at.isoformat()
        updated = views.base_bom_material_detail(self.json_request(
            "patch",
            f"/api/product-archive/base-bom/{first.pk}/",
            {"revision": stale_revision, "materialName": "已更新物料"},
        ), first.pk)
        self.assertEqual(updated.status_code, 200)

        stale = views.base_bom_material_detail(self.json_request(
            "patch",
            f"/api/product-archive/base-bom/{first.pk}/",
            {"revision": stale_revision, "materialName": "覆盖更新"},
        ), first.pk)
        self.assertEqual(stale.status_code, 409)

    def test_soft_delete_and_restore(self):
        item = ProductArchiveBaseBomMaterial.objects.create(
            material_code="BOM-DELETE",
            material_name="待删除物料",
        )
        deleted = views.base_bom_material_detail(self.json_request(
            "delete",
            f"/api/product-archive/base-bom/{item.pk}/",
            {"revision": item.updated_at.isoformat()},
        ), item.pk)
        deleted_payload = self.response_json(deleted)
        self.assertEqual(deleted.status_code, 200)
        self.assertTrue(deleted_payload["item"]["deleted"])
        self.assertEqual(deleted_payload["item"]["materialStatus"], "废弃")
        item.refresh_from_db()
        self.assertEqual(item.material_status, "废弃")

        recycle = views.base_bom_materials(self.factory.get(
            "/api/product-archive/base-bom/",
            {"deleted": "1"},
        ))
        self.assertEqual(self.response_json(recycle)["total"], 1)

        restored = views.base_bom_material_restore(self.json_request(
            "post",
            f"/api/product-archive/base-bom/{item.pk}/restore/",
            {"revision": deleted_payload["item"]["revision"]},
        ), item.pk)
        self.assertEqual(restored.status_code, 200)
        restored_payload = self.response_json(restored)
        self.assertFalse(restored_payload["item"]["deleted"])
        self.assertEqual(restored_payload["item"]["materialStatus"], "启用")
        item.refresh_from_db()
        self.assertEqual(item.material_status, "启用")

    def test_standard_bom_protects_identity_and_keeps_recycled_material(self):
        product = ProductArchiveProduct.objects.create(
            kingdee_code="P-BOM-PROTECTED",
            name="生效BOM产品",
            product_domain="自制设备",
        )
        material = ProductArchiveBaseBomMaterial.objects.create(
            material_code="BOM-PROTECTED",
            drawing_number="P-BOM-PROTECTED-001",
            material_name="受保护零件",
            material_spec="V1",
            material_category="零件",
            supply_type="自制",
        )
        active_material = ProductArchiveBaseBomMaterial.objects.create(
            material_code="BOM-ACTIVE-SIBLING",
            material_name="正常零件",
            material_category="零件",
            supply_type="自制",
        )
        bom = ProductArchiveStandardBom.objects.create(product=product)
        ProductArchiveStandardBomNode.objects.create(
            bom=bom,
            material=material,
            node_type=ProductArchiveStandardBomNode.NODE_PART,
            quantity="1",
            sort_order=1,
        )
        ProductArchiveStandardBomNode.objects.create(
            bom=bom,
            material=active_material,
            node_type=ProductArchiveStandardBomNode.NODE_PART,
            quantity="1",
            sort_order=2,
        )
        identity_update = views.base_bom_material_detail(self.json_request(
            "patch",
            f"/api/product-archive/base-bom/{material.pk}/",
            {"revision": material.updated_at.isoformat(), "materialSpec": "V2"},
        ), material.pk)
        self.assertEqual(identity_update.status_code, 409)
        self.assertIn("物料规格", self.response_json(identity_update)["message"])
        material.refresh_from_db()
        self.assertEqual(material.material_spec, "V1")

        enrichment = views.base_bom_material_detail(self.json_request(
            "patch",
            f"/api/product-archive/base-bom/{material.pk}/",
            {
                "revision": material.updated_at.isoformat(),
                "workshopProcess": ["钣金下料", "钣金折弯", "钣金下料"],
            },
        ), material.pk)
        self.assertEqual(enrichment.status_code, 200)
        material.refresh_from_db()
        self.assertEqual(material.workshop_process, ["钣金下料", "钣金折弯"])
        self.assertEqual(
            self.response_json(enrichment)["item"]["workshopProcess"],
            ["钣金下料", "钣金折弯"],
        )

        process_filter = views.base_bom_materials(self.factory.get(
            "/api/product-archive/base-bom/",
            {"workshopProcess": "钣金折弯"},
        ))
        self.assertEqual(process_filter.status_code, 200)
        self.assertEqual(self.response_json(process_filter)["total"], 1)

        invalid_enrichment = views.base_bom_material_detail(self.json_request(
            "patch",
            f"/api/product-archive/base-bom/{material.pk}/",
            {
                "revision": material.updated_at.isoformat(),
                "workshopProcess": ["随意填写的工艺"],
            },
        ), material.pk)
        self.assertEqual(invalid_enrichment.status_code, 400)
        material.refresh_from_db()
        self.assertEqual(material.workshop_process, ["钣金下料", "钣金折弯"])

        deleted = views.base_bom_material_detail(self.json_request(
            "delete",
            f"/api/product-archive/base-bom/{material.pk}/",
            {"revision": material.updated_at.isoformat()},
        ), material.pk)
        self.assertEqual(deleted.status_code, 200)
        material.refresh_from_db()
        self.assertIsNotNone(material.deleted_at)
        self.assertEqual(material.material_status, "废弃")

        binding_rows = views.product_bom_material_rows_to_dicts(product)
        self.assertEqual(
            [row["materialCode"] for row in binding_rows],
            ["BOM-ACTIVE-SIBLING", "BOM-PROTECTED"],
        )
        self.assertTrue(binding_rows[-1]["deleted"])

        detail_response = views.standard_bom(self.factory.get(
            "/api/product-archive/standard-bom/",
            {"productId": product.pk},
        ))
        detail_payload = self.response_json(detail_response)
        tree_rows = detail_payload["item"]["treeRows"]
        self.assertEqual(
            [row["materialCode"] for row in tree_rows],
            ["BOM-ACTIVE-SIBLING", "BOM-PROTECTED"],
        )
        self.assertEqual(tree_rows[-1]["materialStatus"], "废弃")
        self.assertTrue(tree_rows[-1]["deleted"])

        node_payloads = [{
            "clientId": f"node-{row['id']}",
            "parentClientId": "",
            "materialId": row["materialId"],
            "materialRevision": row["materialRevision"],
            "nodeType": row["nodeType"],
            "quantity": row["quantity"],
            "sortOrder": row["sortOrder"],
            "remark": row["remark"],
            "sourceFields": row["sourceFields"],
        } for row in tree_rows]
        saved = views.standard_bom(self.json_request(
            "patch",
            "/api/product-archive/standard-bom/",
            {
                "productId": product.pk,
                "productRevision": detail_payload["productRevision"],
                "revision": detail_payload["item"]["revision"],
                "nodes": node_payloads,
            },
        ))
        self.assertEqual(saved.status_code, 200)
        saved_payload = self.response_json(saved)
        self.assertEqual(
            [row["materialCode"] for row in saved_payload["item"]["treeRows"]],
            ["BOM-ACTIVE-SIBLING", "BOM-PROTECTED"],
        )

        other_deleted = ProductArchiveBaseBomMaterial.objects.create(
            material_code="BOM-OTHER-DELETED",
            material_name="其他废弃物料",
            material_status="废弃",
            deleted_at=timezone.now(),
        )
        rejected = views.standard_bom(self.json_request(
            "patch",
            "/api/product-archive/standard-bom/",
            {
                "productId": product.pk,
                "productRevision": saved_payload["productRevision"],
                "revision": saved_payload["item"]["revision"],
                "nodes": [
                    *[{**row, "materialRevision": next(
                        item["materialRevision"]
                        for item in saved_payload["item"]["treeRows"]
                        if item["materialId"] == row["materialId"]
                    )} for row in node_payloads],
                    {
                        "clientId": "new-deleted-node",
                        "parentClientId": "",
                        "materialId": other_deleted.pk,
                        "materialRevision": other_deleted.updated_at.isoformat(),
                        "nodeType": ProductArchiveStandardBomNode.NODE_PART,
                        "quantity": "1",
                        "sortOrder": 3,
                        "remark": "",
                        "sourceFields": {},
                    },
                ],
            },
        ))
        self.assertEqual(rejected.status_code, 400)
        self.assertIn("不能向BOM新增", self.response_json(rejected)["message"])

    def test_bom_viewer_can_list_but_cannot_create(self):
        ProductArchiveBomPermission.objects.create(
            key="default",
            viewer_scopes={"employees": [{"id": "U-BOM-READ", "name": "只读用户"}]},
        )
        get_request = set_business_identity(
            self.factory.get("/api/product-archive/base-bom/"),
            "U-BOM-READ",
        )
        post_request = set_business_identity(
            self.json_request(
                "post",
                "/api/product-archive/base-bom/",
                {"materialCode": "BOM-DENIED", "materialName": "禁止新增"},
            ),
            "U-BOM-READ",
        )

        self.assertEqual(views.base_bom_materials(get_request).status_code, 200)
        self.assertEqual(views.base_bom_materials(post_request).status_code, 403)

    def test_bom_administrator_can_maintain(self):
        ProductArchiveBomPermission.objects.create(
            key="default",
            administrator_scopes={"employees": [{"id": "U-BOM-MAINTAIN", "name": "维护用户"}]},
        )
        request = set_business_identity(
            self.json_request(
                "post",
                "/api/product-archive/base-bom/",
                {"materialCode": "BOM-MAINTAIN", "materialName": "维护物料"},
            ),
            "U-BOM-MAINTAIN",
        )

        response = views.base_bom_materials(request)
        payload = self.response_json(response)

        self.assertEqual(response.status_code, 201)
        self.assertEqual(payload["item"]["materialCode"], "BOM-MAINTAIN")

    def test_unassigned_user_cannot_view_bom(self):
        ProductArchiveBomPermission.objects.create(key="default")
        request = set_business_identity(
            self.factory.get("/api/product-archive/base-bom/"),
            "U-BOM-NONE",
        )

        response = views.base_bom_materials(request)

        self.assertEqual(response.status_code, 403)
        self.assertIn("BOM查看权限", self.response_json(response)["message"])

    def test_excluded_department_member_loses_selected_bom_permission(self):
        ProductArchiveBomPermission.objects.create(
            key="default",
            viewer_scopes={
                "departments": [{"id": "D-BOM", "name": "BOM部"}],
                "excludedEmployees": [{"id": "U-BOM-EXCLUDED", "name": "排除用户"}],
            },
        )
        excluded_request = set_business_identity(
            self.factory.get("/api/product-archive/base-bom/"),
            "U-BOM-EXCLUDED",
            department_ids=["D-BOM"],
        )
        included_request = set_business_identity(
            self.factory.get("/api/product-archive/base-bom/"),
            "U-BOM-INCLUDED",
            department_ids=["D-BOM"],
        )

        self.assertEqual(views.base_bom_materials(excluded_request).status_code, 403)
        self.assertEqual(views.base_bom_materials(included_request).status_code, 200)

    def test_product_archive_system_admin_always_has_bom_access(self):
        ProductArchiveBomPermission.objects.create(
            key="default",
            administrator_scopes={"excludedEmployees": [{"id": "U-TEST-SYSTEM-ADMIN"}]},
            viewer_scopes={"excludedEmployees": [{"id": "U-TEST-SYSTEM-ADMIN"}]},
        )

        read_response = views.base_bom_materials(self.factory.get("/api/product-archive/base-bom/"))
        write_response = views.base_bom_materials(self.json_request(
            "post",
            "/api/product-archive/base-bom/",
            {"materialCode": "BOM-SYSTEM-ADMIN", "materialName": "系统管理员物料"},
        ))

        self.assertEqual(read_response.status_code, 200)
        self.assertEqual(write_response.status_code, 201)

    def create_standard_bom(self, product, **overrides):
        payload = {
            "productId": product.pk,
            "productRevision": product.updated_at.isoformat(),
            "seedFromLegacy": False,
            **overrides,
        }
        response = views.standard_bom(self.json_request(
            "post",
            "/api/product-archive/standard-bom/",
            payload,
        ))
        return response, self.response_json(response)

    def test_standard_bom_tree_always_explodes_to_leaf_nodes(self):
        product = ProductArchiveProduct.objects.create(
            kingdee_code="P-STANDARD-BOM",
            name="标准BOM产品",
            product_domain="自制设备",
        )
        component = ProductArchiveBaseBomMaterial.objects.create(
            material_code="ASM-A",
            drawing_number="P-STANDARD-BOM-A",
            material_name="桌腿组件",
            material_category="组件",
            supply_type="自制",
        )
        part = ProductArchiveBaseBomMaterial.objects.create(
            material_code="PART-A",
            drawing_number="P-STANDARD-BOM-A-001",
            material_name="桌腿零件",
            material_category="零件",
            supply_type="自制",
            workshop_process=["钣金下料"],
        )
        raw_material = ProductArchiveBaseBomMaterial.objects.create(
            material_code="RAW-A",
            material_name="冷轧板",
            material_category="原材料",
            supply_type="外购",
        )
        purchased = ProductArchiveBaseBomMaterial.objects.create(
            material_code="BUY-A",
            material_name="外购电源",
            material_category="零件",
            supply_type="外购",
        )
        create_response, create_payload = self.create_standard_bom(product)
        self.assertEqual(create_response.status_code, 201)

        save_response = views.standard_bom(self.json_request(
            "patch",
            "/api/product-archive/standard-bom/",
            {
                "productId": product.pk,
                "revision": create_payload["item"]["revision"],
                "productRevision": create_payload["productRevision"],
                "nodes": [
                    {
                        "clientId": "component",
                        "materialId": component.pk,
                        "materialRevision": component.updated_at.isoformat(),
                        "nodeType": "component",
                        "quantity": "2",
                    },
                    {
                        "clientId": "part",
                        "parentClientId": "component",
                        "materialId": part.pk,
                        "materialRevision": part.updated_at.isoformat(),
                        "nodeType": "part",
                        "quantity": "3",
                    },
                    {
                        "clientId": "raw",
                        "parentClientId": "part",
                        "materialId": raw_material.pk,
                        "materialRevision": raw_material.updated_at.isoformat(),
                        "nodeType": "material",
                        "quantity": "4",
                    },
                    {
                        "clientId": "purchased",
                        "parentClientId": "component",
                        "materialId": purchased.pk,
                        "materialRevision": purchased.updated_at.isoformat(),
                        "nodeType": "purchased",
                        "quantity": "5",
                    },
                ],
            },
        ))
        payload = self.response_json(save_response)

        self.assertEqual(save_response.status_code, 200)
        tree = payload["item"]["treeRows"]
        self.assertEqual(tree[0]["extendedQuantity"], "2")
        self.assertEqual(tree[0]["children"][0]["extendedQuantity"], "6")
        self.assertEqual(tree[0]["children"][0]["children"][0]["extendedQuantity"], "24")
        self.assertEqual(
            {row["materialCode"]: row["quantity"] for row in payload["item"]["explodedRows"]},
            {"RAW-A": "24", "BUY-A": "10"},
        )
        self.assertEqual(ProductArchiveStandardBomNode.objects.count(), 4)

    def test_standard_bom_all_node_types_can_have_children(self):
        product = ProductArchiveProduct.objects.create(
            kingdee_code="P-STANDARD-BOM-ANY-PARENT",
            name="任意节点可拆解产品",
            product_domain="自制设备",
        )
        node_types = ["component", "part", "material", "purchased", "standard", "packaging"]
        materials = [
            ProductArchiveBaseBomMaterial.objects.create(
                material_code=f"ANY-PARENT-{index}",
                material_name=f"可拆解节点{index}",
                supply_type="外购" if index % 2 else "自制",
            )
            for index in range(1, len(node_types) + 1)
        ]
        _response, created = self.create_standard_bom(product)

        response = views.standard_bom(self.json_request(
            "patch",
            "/api/product-archive/standard-bom/",
            {
                "productId": product.pk,
                "revision": created["item"]["revision"],
                "productRevision": created["productRevision"],
                "nodes": [
                    {
                        "clientId": f"node-{index}",
                        "parentClientId": f"node-{index - 1}" if index > 1 else "",
                        "materialId": material.pk,
                        "materialRevision": material.updated_at.isoformat(),
                        "nodeType": node_type,
                        "quantity": 1,
                    }
                    for index, (node_type, material) in enumerate(zip(node_types, materials), start=1)
                ],
            },
        ))

        payload = self.response_json(response)
        self.assertEqual(response.status_code, 200)
        current = payload["item"]["treeRows"][0]
        for expected_type in node_types:
            self.assertEqual(current["nodeType"], expected_type)
            current = current["children"][0] if current["children"] else None
        self.assertIsNone(current)
        self.assertEqual(
            [row["materialCode"] for row in payload["item"]["explodedRows"]],
            ["ANY-PARENT-6"],
        )
        self.assertEqual(ProductArchiveStandardBomNode.objects.count(), len(node_types))

    def test_standard_bom_accepts_more_than_twelve_levels(self):
        product = ProductArchiveProduct.objects.create(
            kingdee_code="P-STANDARD-BOM-DEEP",
            name="深层拆解产品",
            product_domain="自制设备",
        )
        materials = [
            ProductArchiveBaseBomMaterial.objects.create(
                material_code=f"DEEP-NODE-{index:02d}",
                material_name=f"深层节点{index}",
                supply_type="自制",
            )
            for index in range(1, 21)
        ]
        _response, created = self.create_standard_bom(product)

        response = views.standard_bom(self.json_request(
            "patch",
            "/api/product-archive/standard-bom/",
            {
                "productId": product.pk,
                "revision": created["item"]["revision"],
                "productRevision": created["productRevision"],
                "nodes": [
                    {
                        "clientId": f"deep-{index}",
                        "parentClientId": f"deep-{index - 1}" if index > 1 else "",
                        "materialId": material.pk,
                        "materialRevision": material.updated_at.isoformat(),
                        "nodeType": "component" if index < len(materials) else "material",
                        "quantity": 1,
                    }
                    for index, material in enumerate(materials, start=1)
                ],
            },
        ))

        payload = self.response_json(response)
        self.assertEqual(response.status_code, 200)
        current = payload["item"]["treeRows"][0]
        depth = 1
        while current["children"]:
            current = current["children"][0]
            depth += 1
        self.assertEqual(depth, 20)
        self.assertEqual(current["materialCode"], "DEEP-NODE-20")
        self.assertEqual(
            [row["materialCode"] for row in payload["item"]["explodedRows"]],
            ["DEEP-NODE-20"],
        )

    def test_standard_bom_import_previews_and_saves_full_hierarchy(self):
        product = ProductArchiveProduct.objects.create(
            kingdee_code="P-STANDARD-IMPORT",
            name="标准BOM导入产品",
            product_domain="自制设备",
        )
        existing = ProductArchiveBaseBomMaterial.objects.create(
            material_code="IMPORT-CHILD",
            material_name="旧组件名称",
            material_spec="旧规格",
            supply_type="自制",
        )
        entries = [
            {
                "层次": ".1",
                "物料代码": "IMPORT-ROOT",
                "物料名称": "一级组件",
                "物料规格": "ROOT-V1",
                "物料分类": "组件",
                "来源类型": "自制",
                "单位": "套",
                "基本数量": "2.000000",
                "车间工艺": "装配 → 木工",
                "备注": "一级节点",
            },
            {
                "层次": "..2",
                "物料代码": "IMPORT-CHILD",
                "物料名称": "更新后的组件",
                "物料规格": "CHILD-V2",
                "物料分类": "零件",
                "来源类型": "委外",
                "单位": "件",
                "基本数量": "0.000625",
                "车间工艺": "钣金折弯 → 钣金五金",
                "备注": "节点备注",
            },
            {
                "层次": "...3",
                "物料代码": "IMPORT-LEAF",
                "物料名称": "三级物料",
                "物料分类": "原材料",
                "来源类型": "外购",
                "单位": "千克",
                "基本数量": "1.250000",
            },
            {
                "层次": ".1",
                "物料代码": "IMPORT-SECOND-ROOT",
                "物料名称": "第二个一级组件",
                "物料分类": "零件",
                "来源类型": "外购",
                "单位": "个",
                "基本数量": "1.000000",
            },
        ]

        preview_response = views.standard_bom_import(
            self.standard_bom_import_request(product, entries)
        )
        preview_payload = self.response_json(preview_response)

        self.assertEqual(preview_response.status_code, 200)
        self.assertFalse(preview_payload["preview"]["hasErrors"])
        self.assertTrue(preview_payload["preview"]["willCreateBom"])
        self.assertEqual(preview_payload["preview"]["summary"]["nodeCount"], 4)
        self.assertEqual(preview_payload["preview"]["summary"]["topLevelCount"], 2)
        self.assertEqual(preview_payload["preview"]["summary"]["materialCount"], 4)
        self.assertEqual(preview_payload["preview"]["summary"]["recognizedFieldCount"], 25)
        self.assertEqual(preview_payload["preview"]["summary"]["created"], 3)
        self.assertEqual(preview_payload["preview"]["summary"]["reused"], 1)
        self.assertEqual(
            [entry["depth"] for entry in preview_payload["preview"]["entries"]],
            [1, 2, 3, 1],
        )
        self.assertEqual(
            [entry["parentRowNumber"] for entry in preview_payload["preview"]["entries"]],
            [None, 2, 3, None],
        )

        confirm_response = views.standard_bom_import(self.standard_bom_import_request(
            product,
            entries,
            action="confirm",
            productRevision=preview_payload["productRevision"],
            bomRevision=preview_payload["bomRevision"],
            previewFingerprint=preview_payload["preview"]["fingerprint"],
        ))
        payload = self.response_json(confirm_response)

        self.assertEqual(confirm_response.status_code, 200)
        self.assertEqual(payload["item"]["nodeCount"], 4)
        self.assertEqual(len(payload["item"]["treeRows"]), 2)
        self.assertEqual(payload["item"]["treeRows"][0]["children"][0]["materialCode"], "IMPORT-CHILD")
        self.assertEqual(
            payload["item"]["treeRows"][0]["children"][0]["children"][0]["materialCode"],
            "IMPORT-LEAF",
        )
        existing.refresh_from_db()
        self.assertEqual(existing.material_name, "旧组件名称")
        self.assertEqual(existing.material_spec, "旧规格")
        self.assertEqual(existing.material_category, "")
        self.assertEqual(existing.supply_type, "自制")
        self.assertEqual(existing.unit, "")
        self.assertEqual(existing.workshop_process, [])
        self.assertEqual(existing.material_status, "启用")
        child_node = ProductArchiveStandardBomNode.objects.get(material=existing)
        self.assertEqual(child_node.quantity, Decimal("0.000625"))
        self.assertEqual(child_node.source_level, "..2")
        self.assertEqual(child_node.remark, "节点备注")
        self.assertEqual(
            set(child_node.source_payload),
            {"层次", "物料代码", "基本数量", "备注"},
        )

    def test_standard_bom_import_ignores_cumulative_and_extra_columns(self):
        product = ProductArchiveProduct.objects.create(
            kingdee_code="P-STANDARD-IMPORT-EXTRA",
            name="标准BOM额外列产品",
            product_domain="自制设备",
        )
        existing = ProductArchiveBaseBomMaterial.objects.create(
            material_code="IMPORT-KEEP",
            material_name="保留原名称",
            material_spec="保留原规格",
            material_category="零件",
            supply_type="外购",
            unit="件",
            workshop_process=["装配"],
            material_status="废弃",
            deleted_at=timezone.now(),
        )
        headers = [*views.STANDARD_BOM_IMPORT_LABELS, "合计数量", "单件体积", "成品体积（含包装）", "供应商自定义列"]
        entries = [{
            "层次": ".1",
            "物料代码": "IMPORT-KEEP",
            "基本数量": "3",
            "合计数量": "999999",
            "单件体积": "0.08",
            "成品体积（含包装）": "0.12",
            "供应商自定义列": "完全忽略",
        }]

        preview_response = views.standard_bom_import(self.standard_bom_import_request(
            product,
            entries,
            headers=headers,
        ))
        preview_payload = self.response_json(preview_response)

        self.assertEqual(preview_response.status_code, 200)
        self.assertFalse(preview_payload["preview"]["hasErrors"])
        self.assertNotIn("合计数量", preview_payload["preview"]["entries"][0]["sourceFields"])
        self.assertNotIn("单件体积", preview_payload["preview"]["entries"][0]["sourceFields"])
        self.assertNotIn("成品体积（含包装）", preview_payload["preview"]["entries"][0]["sourceFields"])
        self.assertNotIn("供应商自定义列", preview_payload["preview"]["entries"][0]["sourceFields"])
        self.assertEqual(preview_payload["preview"]["entries"][0]["materialName"], "保留原名称")
        self.assertEqual(preview_payload["preview"]["entries"][0]["materialSpec"], "保留原规格")

        confirm_response = views.standard_bom_import(self.standard_bom_import_request(
            product,
            entries,
            headers=headers,
            action="confirm",
            productRevision=preview_payload["productRevision"],
            bomRevision=preview_payload["bomRevision"],
            previewFingerprint=preview_payload["preview"]["fingerprint"],
        ))
        self.assertEqual(confirm_response.status_code, 200)
        existing.refresh_from_db()
        self.assertEqual(existing.material_name, "保留原名称")
        self.assertEqual(existing.material_spec, "保留原规格")
        self.assertEqual(existing.material_category, "零件")
        self.assertEqual(existing.supply_type, "外购")
        self.assertEqual(existing.unit, "件")
        self.assertEqual(existing.workshop_process, ["装配"])
        self.assertEqual(existing.material_status, "废弃")
        self.assertIsNotNone(existing.deleted_at)
        node = ProductArchiveStandardBomNode.objects.get(material=existing)
        self.assertEqual(node.quantity, Decimal("3.000000"))

    def test_standard_bom_import_accepts_converted_kingdee_format(self):
        product = ProductArchiveProduct.objects.create(
            kingdee_code="P-STANDARD-IMPORT-KINGDEE",
            name="金蝶转换格式产品",
            product_domain="自制设备",
        )
        headers = [
            "序号",
            "物料名称 / 规格",
            "物料代码",
            "物料分类",
            "来源类型",
            "单位",
            "基本数量",
            "合计数量",
            "车间工艺",
            "物料新代码（新BOM系统）",
            "物料全称",
            "物料简称",
            "材料",
            "净重",
            "毛重",
            "计时工时（时）",
            "计时工价（元）",
            "计件工时（时）",
            "计件工价（元）",
            "一级科目",
            "二级科目",
            "三级科目",
        ]
        entries = [
            {
                "序号": ".1",
                "物料名称 / 规格": "桌腿组件 / 1200*600",
                "物料代码": "KD-CONVERTED-ROOT",
                "物料分类": "组件",
                "来源类型": "自制",
                "单位": "件",
                "基本数量": "2",
                "合计数量": "2",
                "物料全称": "桌腿组件",
                "一级科目": "组件",
                "二级科目": "自制组件",
                "三级科目": "钣金组件",
            },
            {
                "序号": "..2",
                "物料名称 / 规格": "钢板 / Q235B",
                "物料代码": "KD-CONVERTED-CHILD",
                "物料分类": "原材料",
                "来源类型": "外购",
                "单位": "kg",
                "基本数量": "3",
                "合计数量": "6",
                "物料全称": "钢板",
                "一级科目": "金属原材料",
                "二级科目": "金属零件",
                "三级科目": "板材零件",
            },
        ]

        preview_response = views.standard_bom_import(self.standard_bom_import_request(
            product,
            entries,
            headers=headers,
        ))
        preview_payload = self.response_json(preview_response)
        self.assertEqual(preview_response.status_code, 200)
        self.assertFalse(preview_payload["preview"]["hasErrors"])
        self.assertEqual([row["depth"] for row in preview_payload["preview"]["entries"]], [1, 2])

        confirm_response = views.standard_bom_import(self.standard_bom_import_request(
            product,
            entries,
            headers=headers,
            action="confirm",
            productRevision=preview_payload["productRevision"],
            bomRevision=preview_payload["bomRevision"],
            previewFingerprint=preview_payload["preview"]["fingerprint"],
        ))
        self.assertEqual(confirm_response.status_code, 200)
        root = ProductArchiveBaseBomMaterial.objects.get(material_code="KD-CONVERTED-ROOT")
        child = ProductArchiveBaseBomMaterial.objects.get(material_code="KD-CONVERTED-CHILD")
        self.assertEqual(root.material_name, "桌腿组件")
        self.assertEqual(root.material_spec, "1200*600")
        self.assertEqual(root.subject_level_three, "钣金组件")
        self.assertEqual(child.material_name, "钢板")
        self.assertEqual(child.material_spec, "Q235B")
        self.assertEqual(child.subject_level_one, "金属原材料")
        child_node = ProductArchiveStandardBomNode.objects.get(material=child)
        self.assertEqual(child_node.parent.material_id, root.pk)
        self.assertEqual(child_node.quantity, Decimal("3.000000"))

    def test_standard_bom_import_reuses_existing_material_without_updating_shared_data(self):
        product = ProductArchiveProduct.objects.create(
            kingdee_code="P-STANDARD-IMPORT-SHARED",
            name="共享物料导入产品",
            product_domain="自制设备",
        )
        other_product = ProductArchiveProduct.objects.create(
            kingdee_code="P-STANDARD-IMPORT-OTHER",
            name="其他引用产品",
            product_domain="自制设备",
        )
        existing = ProductArchiveBaseBomMaterial.objects.create(
            material_code="IMPORT-SHARED",
            material_name="共享组件",
            material_spec="旧规格",
            material_category="组件",
            supply_type="自制",
            unit="件",
            new_material_code="OLD-CODE",
            material_full_name="旧全称",
            gross_weight=Decimal("8.500000"),
        )
        other_bom = ProductArchiveStandardBom.objects.create(product=other_product)
        ProductArchiveStandardBomNode.objects.create(
            bom=other_bom,
            material=existing,
            node_type=ProductArchiveStandardBomNode.NODE_COMPONENT,
            quantity=Decimal("1"),
        )
        entries = [{
            "层次": ".1",
            "物料代码": "import-shared",
            "物料名称": "共享组件",
            "物料规格": "新规格",
            "物料分类": "错误分类",
            "来源类型": "错误来源",
            "单位": "件",
            "基本数量": "2",
            "车间工艺": "错误工艺",
            "物料新代码（新BOM系统）": "new-code",
            "物料全称": "共享组件完整名称",
            "一级科目": "组件",
            "二级科目": "自制组件",
            "三级科目": "钣金组件",
            "净重": "不是数字",
            "毛重": "",
            "备注": "共享节点",
        }]

        preview_response = views.standard_bom_import(self.standard_bom_import_request(
            product,
            entries,
            headers=list(views.STANDARD_BOM_IMPORT_TEMPLATE_LABELS),
        ))
        preview_payload = self.response_json(preview_response)
        summary = preview_payload["preview"]["summary"]
        entry = preview_payload["preview"]["entries"][0]

        self.assertEqual(preview_response.status_code, 200)
        self.assertFalse(preview_payload["preview"]["hasErrors"])
        self.assertEqual(summary["created"], 0)
        self.assertEqual(summary["reused"], 1)
        self.assertEqual(entry["materialAction"], "reuse")
        self.assertEqual(entry["materialName"], "共享组件")
        self.assertEqual(entry["materialSpec"], "旧规格")
        self.assertEqual(entry["supplyType"], "自制")
        self.assertEqual(entry["changes"], [])

        confirm_response = views.standard_bom_import(self.standard_bom_import_request(
            product,
            entries,
            action="confirm",
            headers=list(views.STANDARD_BOM_IMPORT_TEMPLATE_LABELS),
            productRevision=preview_payload["productRevision"],
            bomRevision=preview_payload["bomRevision"],
            previewFingerprint=preview_payload["preview"]["fingerprint"],
        ))
        self.assertEqual(confirm_response.status_code, 200)
        existing.refresh_from_db()
        self.assertEqual(existing.material_spec, "旧规格")
        self.assertEqual(existing.new_material_code, "OLD-CODE")
        self.assertEqual(existing.material_full_name, "旧全称")
        self.assertEqual(existing.subject_level_one, "")
        self.assertEqual(existing.subject_level_two, "")
        self.assertEqual(existing.subject_level_three, "")
        self.assertIsNone(existing.net_weight)
        self.assertEqual(existing.gross_weight, Decimal("8.500000"))
        self.assertEqual(existing.workshop_process, [])
        self.assertTrue(ProductArchiveStandardBomNode.objects.filter(
            bom=other_bom,
            material=existing,
        ).exists())

    def test_standard_bom_import_unlinks_missing_nodes_without_deleting_materials(self):
        product = ProductArchiveProduct.objects.create(
            kingdee_code="P-STANDARD-IMPORT-UNLINK",
            name="解绑导入产品",
            product_domain="自制设备",
        )
        kept_material = ProductArchiveBaseBomMaterial.objects.create(
            material_code="IMPORT-KEEP-NODE",
            material_name="保留节点",
        )
        removed_material = ProductArchiveBaseBomMaterial.objects.create(
            material_code="IMPORT-REMOVE-NODE",
            material_name="待解绑节点",
        )
        bom = ProductArchiveStandardBom.objects.create(product=product)
        ProductArchiveStandardBomNode.objects.create(
            bom=bom,
            material=kept_material,
            quantity=Decimal("1"),
            sort_order=1,
        )
        ProductArchiveStandardBomNode.objects.create(
            bom=bom,
            material=removed_material,
            quantity=Decimal("1"),
            sort_order=2,
        )
        entries = [{
            "层次": ".1",
            "物料代码": kept_material.material_code,
            "物料名称": "Excel 中的名称会被忽略",
            "基本数量": "5",
        }]

        preview_response = views.standard_bom_import(self.standard_bom_import_request(product, entries))
        preview_payload = self.response_json(preview_response)
        self.assertEqual(preview_response.status_code, 200)
        self.assertEqual(preview_payload["preview"]["summary"]["unlinked"], 1)

        confirm_response = views.standard_bom_import(self.standard_bom_import_request(
            product,
            entries,
            action="confirm",
            productRevision=preview_payload["productRevision"],
            bomRevision=preview_payload["bomRevision"],
            previewFingerprint=preview_payload["preview"]["fingerprint"],
        ))
        self.assertEqual(confirm_response.status_code, 200)
        self.assertEqual(
            list(bom.nodes.values_list("material__material_code", flat=True)),
            [kept_material.material_code],
        )
        self.assertTrue(ProductArchiveBaseBomMaterial.objects.filter(pk=removed_material.pk).exists())
        kept_material.refresh_from_db()
        self.assertEqual(kept_material.material_name, "保留节点")

    def test_standard_bom_import_uses_latest_existing_material_without_reparse(self):
        product = ProductArchiveProduct.objects.create(
            kingdee_code="P-STANDARD-IMPORT-LATEST",
            name="引用最新物料产品",
            product_domain="自制设备",
        )
        material = ProductArchiveBaseBomMaterial.objects.create(
            material_code="IMPORT-LATEST-MATERIAL",
            material_name="预览时名称",
            material_spec="预览时规格",
        )
        entries = [{
            "层次": ".1",
            "物料代码": material.material_code,
            "物料名称": "Excel 名称",
            "物料规格": "Excel 规格",
            "基本数量": "2",
        }]

        preview_response = views.standard_bom_import(self.standard_bom_import_request(product, entries))
        preview_payload = self.response_json(preview_response)
        material.material_name = "确认前更新的库内名称"
        material.material_spec = "确认前更新的库内规格"
        material.save(update_fields=["material_name", "material_spec", "updated_at"])

        confirm_response = views.standard_bom_import(self.standard_bom_import_request(
            product,
            entries,
            action="confirm",
            productRevision=preview_payload["productRevision"],
            bomRevision=preview_payload["bomRevision"],
            previewFingerprint=preview_payload["preview"]["fingerprint"],
        ))
        self.assertEqual(confirm_response.status_code, 200)
        node = ProductArchiveStandardBomNode.objects.select_related("material").get(
            bom__product=product,
        )
        self.assertEqual(node.material_id, material.pk)
        self.assertEqual(node.material.material_name, "确认前更新的库内名称")
        self.assertEqual(node.material.material_spec, "确认前更新的库内规格")

    def test_standard_bom_import_rejects_material_inside_its_own_descendants(self):
        product = ProductArchiveProduct.objects.create(
            kingdee_code="P-STANDARD-IMPORT-SELF",
            name="自引用导入产品",
            product_domain="自制设备",
        )
        entries = [
            {
                "层次": ".1",
                "物料代码": "SELF-001",
                "物料名称": "自引用组件",
                "物料分类": "组件",
                "基本数量": "1",
            },
            {
                "层次": "..2",
                "物料代码": "SELF-001",
                "物料名称": "自引用组件",
                "物料分类": "组件",
                "基本数量": "1",
            },
        ]

        preview_response = views.standard_bom_import(
            self.standard_bom_import_request(product, entries)
        )
        preview_payload = self.response_json(preview_response)

        self.assertEqual(preview_response.status_code, 200)
        self.assertTrue(preview_payload["preview"]["hasErrors"])
        self.assertIn(
            "同一物料不能出现在自己的下级层级中",
            preview_payload["preview"]["entries"][1]["errors"],
        )
        self.assertFalse(ProductArchiveStandardBom.objects.filter(product=product).exists())

    def test_standard_bom_export_has_requested_columns(self):
        product = ProductArchiveProduct.objects.create(
            kingdee_code="KD-EXPORT-001",
            name="标准BOM导出产品",
            short_name="导出简称",
            model="规格A",
            product_domain="自制设备",
        )
        legacy_product = ProductArchiveProduct.objects.create(
            kingdee_code="P-STANDARD-EXPORT-LEGACY",
            name="老BOM导出产品",
            short_name="老简称",
            model="规格B",
            product_domain="自制设备",
            payload={"kingdeeCode": "KD-LEGACY-001"},
        )
        root_material = ProductArchiveBaseBomMaterial.objects.create(
            material_code="1.2.03.0001",
            material_name="导出一级组件",
            material_spec="ROOT-V1",
            material_category="组件",
            supply_type="自制",
            unit="套",
        )
        child_material = ProductArchiveBaseBomMaterial.objects.create(
            material_code="01.002.0003",
            material_name="导出二级零件",
            material_spec="CHILD-V2",
            material_category="零件",
            supply_type="外购",
            unit="件",
            workshop_process=["钣金下料", "钣金折弯"],
        )
        bom = ProductArchiveStandardBom.objects.create(product=product)
        root = ProductArchiveStandardBomNode.objects.create(
            bom=bom,
            material=root_material,
            node_type="component",
            quantity=Decimal("2.5"),
            sort_order=1,
        )
        ProductArchiveStandardBomNode.objects.create(
            bom=bom,
            parent=root,
            material=child_material,
            node_type="purchased",
            quantity=Decimal("0.000625"),
            sort_order=1,
            remark="导出后仍需保留",
        )

        response = views.standard_bom_export(self.factory.get(
            "/api/product-archive/standard-bom/export/",
            {"productId": product.pk},
        ))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response["Content-Type"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        self.assertIn("filename=BOM.xlsx", response["Content-Disposition"])
        self.assertIn(f"filename*=UTF-8''{quote('BOM_KD-EXPORT-001_导出简称_规格A.xlsx')}", response["Content-Disposition"])
        self.assertEqual(response["X-BOM-Node-Count"], "2")
        self.assertEqual(views.standard_bom_export_filename(legacy_product), "BOM_P-STANDARD-EXPORT-LEGACY_老简称_规格B.xlsx")
        with zipfile.ZipFile(io.BytesIO(response.content)) as package:
            workbook_xml = package.read("xl/workbook.xml").decode("utf-8")
            self.assertIn('<sheet name="产品BOM"', workbook_xml)
            self.assertIn("xl/worksheets/sheet1.xml", package.namelist())
            self.assertNotIn("xl/worksheets/sheet2.xml", package.namelist())

        raw_export_rows = views.base_bom_import_row_values_from_xlsx(SimpleUploadedFile(
            "检查导出字段.xlsx",
            response.content,
            content_type=response["Content-Type"],
        ))
        self.assertEqual(raw_export_rows[0], list(views.STANDARD_BOM_EXPORT_LABELS))
        self.assertEqual(
            raw_export_rows[0],
            ["层次", "物料名称", "物料代码", "物料规格", "物料分类", "来源类型", "一级科目", "二级科目", "三级科目", "单位", "基本数量", "合计数量", "车间工艺", "备注"],
        )
        self.assertEqual(len(raw_export_rows[0]), 14)
        self.assertEqual(raw_export_rows[1][10], "2.5")
        self.assertEqual(raw_export_rows[1][11], "2.5")
        self.assertEqual(raw_export_rows[2][4], "零件")
        self.assertEqual(raw_export_rows[2][5], "外购")
        self.assertEqual(raw_export_rows[2][10], "0.000625")
        self.assertEqual(raw_export_rows[2][11], "0.0015625")
        self.assertEqual(raw_export_rows[2][12], "钣金下料 → 钣金折弯")
        self.assertEqual(raw_export_rows[2][13], "导出后仍需保留")

    def test_standard_bom_import_rejects_cross_level_without_writes(self):
        product = ProductArchiveProduct.objects.create(
            kingdee_code="P-STANDARD-IMPORT-BAD-LEVEL",
            name="非法层级导入产品",
            product_domain="自制设备",
        )
        entries = [
            {"层次": ".1", "物料代码": "LEVEL-ROOT", "物料名称": "一级", "基本数量": "1"},
            {"层次": "...3", "物料代码": "LEVEL-CHILD", "物料名称": "跨级三级", "基本数量": "1"},
        ]

        preview_response = views.standard_bom_import(
            self.standard_bom_import_request(product, entries)
        )
        preview_payload = self.response_json(preview_response)

        self.assertEqual(preview_response.status_code, 200)
        self.assertTrue(preview_payload["preview"]["hasErrors"])
        self.assertIn("层级不能跨级", "；".join(preview_payload["preview"]["entries"][1]["errors"]))

        confirm_response = views.standard_bom_import(self.standard_bom_import_request(
            product,
            entries,
            action="confirm",
            productRevision=preview_payload["productRevision"],
            bomRevision=preview_payload["bomRevision"],
            previewFingerprint=preview_payload["preview"]["fingerprint"],
        ))
        self.assertEqual(confirm_response.status_code, 400)
        self.assertFalse(ProductArchiveStandardBom.objects.filter(product=product).exists())
        self.assertFalse(ProductArchiveBaseBomMaterial.objects.filter(material_code__startswith="LEVEL-").exists())

    def test_standard_bom_import_rejects_stale_preview_and_missing_header(self):
        product = ProductArchiveProduct.objects.create(
            kingdee_code="P-STANDARD-IMPORT-STALE",
            name="过期预览产品",
            product_domain="自制设备",
        )
        entries = [
            {"层次": ".1", "物料代码": "STALE-ROOT", "物料名称": "一级", "基本数量": "1"},
        ]
        preview_response = views.standard_bom_import(
            self.standard_bom_import_request(product, entries)
        )
        preview_payload = self.response_json(preview_response)
        product.name = "预览后被修改"
        product.save()

        stale_response = views.standard_bom_import(self.standard_bom_import_request(
            product,
            entries,
            action="confirm",
            productRevision=preview_payload["productRevision"],
            bomRevision=preview_payload["bomRevision"],
            previewFingerprint=preview_payload["preview"]["fingerprint"],
        ))
        self.assertEqual(stale_response.status_code, 409)
        self.assertFalse(ProductArchiveStandardBom.objects.filter(product=product).exists())
        self.assertFalse(ProductArchiveBaseBomMaterial.objects.filter(material_code="STALE-ROOT").exists())

        missing_header_response = views.standard_bom_import(self.standard_bom_import_request(
            product,
            entries,
            headers=[label for label in views.STANDARD_BOM_IMPORT_LABELS if label != "基本数量"],
        ))
        self.assertEqual(missing_header_response.status_code, 400)
        self.assertIn("基本数量", self.response_json(missing_header_response)["message"])

    def test_standard_bom_is_unique_and_rejects_stale_direct_save(self):
        product = ProductArchiveProduct.objects.create(
            kingdee_code="P-STANDARD-BOM-UNIQUE",
            name="唯一BOM产品",
            product_domain="自制设备",
        )
        material = ProductArchiveBaseBomMaterial.objects.create(
            material_code="UNIQUE-PART",
            material_name="唯一BOM零件",
            supply_type="自制",
        )
        _response, created = self.create_standard_bom(product)
        saved_response = views.standard_bom(self.json_request(
            "patch",
            "/api/product-archive/standard-bom/",
            {
                "productId": product.pk,
                "revision": created["item"]["revision"],
                "productRevision": created["productRevision"],
                "nodes": [{
                    "clientId": "part",
                    "materialId": material.pk,
                    "materialRevision": material.updated_at.isoformat(),
                    "nodeType": "part",
                    "quantity": 1,
                }],
            },
        ))
        saved = self.response_json(saved_response)

        self.assertEqual(saved_response.status_code, 200)
        self.assertEqual(saved["item"]["nodeCount"], 1)

        duplicate_response, _duplicate = self.create_standard_bom(
            ProductArchiveProduct.objects.get(pk=product.pk),
        )
        self.assertEqual(duplicate_response.status_code, 409)
        self.assertEqual(ProductArchiveStandardBom.objects.filter(product=product).count(), 1)

        stale_save = views.standard_bom(self.json_request(
            "patch",
            "/api/product-archive/standard-bom/",
            {
                "productId": product.pk,
                "revision": created["item"]["revision"],
                "productRevision": created["productRevision"],
                "nodes": [],
            },
        ))
        self.assertEqual(stale_save.status_code, 409)
        self.assertEqual(ProductArchiveStandardBomNode.objects.filter(bom__product=product).count(), 1)

    def test_standard_bom_can_be_created_with_nodes_in_one_request(self):
        product = ProductArchiveProduct.objects.create(
            kingdee_code="P-STANDARD-BOM-FIRST-SAVE",
            name="首次保存创建BOM产品",
            product_domain="自制设备",
        )
        material = ProductArchiveBaseBomMaterial.objects.create(
            material_code="FIRST-SAVE-PART",
            material_name="首次保存零件",
            supply_type="自制",
        )

        response, payload = self.create_standard_bom(
            product,
            nodes=[{
                "clientId": "first-save-part",
                "materialId": material.pk,
                "materialRevision": material.updated_at.isoformat(),
                "nodeType": "part",
                "quantity": "2",
            }],
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(payload["item"]["nodeCount"], 1)
        self.assertEqual(
            ProductArchiveStandardBomNode.objects.get(bom__product=product).quantity,
            Decimal("2"),
        )

    def test_standard_bom_viewer_can_view_but_not_create(self):
        product = ProductArchiveProduct.objects.create(
            kingdee_code="P-STANDARD-BOM-READONLY",
            name="只读产品",
            product_domain="自制设备",
        )
        ProductArchiveFieldPermissionGroup.objects.create(
            name="标准BOM只读",
            scopes={"employees": [{"id": "U-BOM-TREE-READ"}]},
            field_permissions={"name": "readonly"},
        )
        ProductArchiveBomPermission.objects.create(
            key="default",
            viewer_scopes={"employees": [{"id": "U-BOM-TREE-READ"}]},
        )
        get_request = set_business_identity(
            self.factory.get("/api/product-archive/standard-bom/", {"productId": product.pk}),
            "U-BOM-TREE-READ",
        )
        post_request = set_business_identity(
            self.json_request(
                "post",
                "/api/product-archive/standard-bom/",
                {
                    "productId": product.pk,
                    "productRevision": product.updated_at.isoformat(),
                },
            ),
            "U-BOM-TREE-READ",
        )

        self.assertEqual(views.standard_bom(get_request).status_code, 200)
        self.assertEqual(views.standard_bom(post_request).status_code, 403)

    def test_standard_bom_import_defaults_gross_weight_for_new_material(self):
        product = ProductArchiveProduct.objects.create(
            kingdee_code="P-STANDARD-BOM-WEIGHT",
            name="结构导入毛重产品",
            product_domain="自制设备",
        )
        entries = [{
            "层次": ".1",
            "物料代码": "STANDARD-WEIGHT-001",
            "物料名称": "结构导入物料",
            "物料分类": "零件",
            "来源类型": "自制",
            "单位": "件",
            "基本数量": "1",
            "净重": "0.000005",
            "毛重": "",
        }]
        headers = list(views.STANDARD_BOM_IMPORT_TEMPLATE_LABELS)
        preview_response = views.standard_bom_import(self.standard_bom_import_request(
            product,
            entries,
            headers=headers,
        ))
        preview_payload = self.response_json(preview_response)
        self.assertEqual(preview_response.status_code, 200)
        self.assertFalse(preview_payload["preview"]["hasErrors"])

        confirm_response = views.standard_bom_import(self.standard_bom_import_request(
            product,
            entries,
            headers=headers,
            action="confirm",
            productRevision=preview_payload["productRevision"],
            bomRevision=preview_payload["bomRevision"],
            previewFingerprint=preview_payload["preview"]["fingerprint"],
        ))
        self.assertEqual(confirm_response.status_code, 200)
        material = ProductArchiveBaseBomMaterial.objects.get(material_code="STANDARD-WEIGHT-001")
        self.assertEqual(material.net_weight, Decimal("0.000005"))
        self.assertEqual(material.gross_weight, Decimal("0.000007"))

    def test_bom_confirmation_uses_six_calendar_months_and_expires_on_read(self):
        material = ProductArchiveBaseBomMaterial.objects.create(
            material_code="CONFIRMATION-MATERIAL-001",
            material_name="确认测试物料",
        )
        confirmed_at = timezone.make_aware(
            datetime(2026, 8, 31, 10, 30),
            timezone.get_current_timezone(),
        )
        with patch("product_archive.views.timezone.now", return_value=confirmed_at):
            response = views.base_bom_material_detail(self.json_request(
                "patch",
                f"/api/product-archive/base-bom/{material.pk}/",
                {
                    "revision": material.updated_at.isoformat(),
                    "drawingConfirmed": True,
                    "workshopSampleConfirmed": True,
                    "drawingConfirmedAt": "2099-01-01T00:00:00Z",
                    "drawingConfirmedBy": "伪造人员",
                },
            ), material.pk)
        payload = self.response_json(response)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(payload["item"]["drawingConfirmed"])
        self.assertTrue(payload["item"]["workshopSampleConfirmed"])
        self.assertEqual(payload["item"]["drawingConfirmedBy"], "测试系统管理员")
        self.assertEqual(payload["item"]["drawingConfirmedAt"], confirmed_at.isoformat())
        self.assertEqual(
            payload["item"]["drawingConfirmationExpiresAt"],
            timezone.make_aware(datetime(2027, 2, 28, 10, 30), timezone.get_current_timezone()).isoformat(),
        )
        self.assertEqual(payload["item"]["bomConfirmationValidityMonths"], 6)
        self.assertEqual(payload["item"]["drawingConfirmationStatus"], "已确认")

        material.refresh_from_db()
        original_revision = material.updated_at.isoformat()
        later = timezone.make_aware(
            datetime(2026, 12, 1, 9, 0),
            timezone.get_current_timezone(),
        )
        with patch("product_archive.views.timezone.now", return_value=later):
            repeated = views.base_bom_material_detail(self.json_request(
                "patch",
                f"/api/product-archive/base-bom/{material.pk}/",
                {
                    "revision": original_revision,
                    "drawingConfirmed": True,
                },
            ), material.pk)
        repeated_payload = self.response_json(repeated)
        self.assertEqual(repeated.status_code, 200)
        self.assertEqual(repeated_payload["item"]["drawingConfirmedAt"], confirmed_at.isoformat())
        self.assertEqual(repeated_payload["item"]["drawingConfirmedBy"], "测试系统管理员")

        material.refresh_from_db()
        with patch(
            "product_archive.views.timezone.now",
            return_value=timezone.make_aware(datetime(2027, 2, 28, 10, 30), timezone.get_current_timezone()),
        ):
            expired = views.base_bom_material_detail(
                self.factory.get(f"/api/product-archive/base-bom/{material.pk}/"),
                material.pk,
            )
        expired_payload = self.response_json(expired)
        self.assertEqual(expired.status_code, 200)
        self.assertFalse(expired_payload["item"]["drawingConfirmed"])
        self.assertFalse(expired_payload["item"]["workshopSampleConfirmed"])
        self.assertEqual(expired_payload["item"]["drawingConfirmationStatus"], "已过期")
        self.assertEqual(expired_payload["item"]["workshopSampleConfirmationStatus"], "已过期")
        material.refresh_from_db()
        self.assertFalse(material.drawing_confirmed)
        self.assertFalse(material.workshop_sample_confirmed)
        self.assertTrue(material.drawing_confirmed_at)

    def test_bom_confirmation_can_be_cancelled_and_invalid_values_are_rejected(self):
        material = ProductArchiveBaseBomMaterial.objects.create(
            material_code="CONFIRMATION-MATERIAL-002",
            material_name="取消确认测试物料",
        )
        now = timezone.make_aware(datetime(2026, 8, 26, 8, 0), timezone.get_current_timezone())
        with patch("product_archive.views.timezone.now", return_value=now):
            confirmed = views.base_bom_material_detail(self.json_request(
                "patch",
                f"/api/product-archive/base-bom/{material.pk}/",
                {
                    "revision": material.updated_at.isoformat(),
                    "drawingConfirmed": True,
                },
            ), material.pk)
        self.assertEqual(confirmed.status_code, 200)
        material.refresh_from_db()

        invalid = views.base_bom_material_detail(self.json_request(
            "patch",
            f"/api/product-archive/base-bom/{material.pk}/",
            {
                "revision": material.updated_at.isoformat(),
                "drawingConfirmed": "maybe",
            },
        ), material.pk)
        self.assertEqual(invalid.status_code, 400)
        material.refresh_from_db()
        self.assertTrue(material.drawing_confirmed)

        cancelled = views.base_bom_material_detail(self.json_request(
            "patch",
            f"/api/product-archive/base-bom/{material.pk}/",
            {
                "revision": material.updated_at.isoformat(),
                "drawingConfirmed": False,
            },
        ), material.pk)
        cancelled_payload = self.response_json(cancelled)
        self.assertEqual(cancelled.status_code, 200)
        self.assertFalse(cancelled_payload["item"]["drawingConfirmed"])
        self.assertEqual(cancelled_payload["item"]["drawingConfirmedAt"], "")
        self.assertEqual(cancelled_payload["item"]["drawingConfirmedBy"], "")

    def test_standard_bom_and_combination_payloads_include_material_confirmations(self):
        product = ProductArchiveProduct.objects.create(
            kingdee_code="P-CONFIRMATION-PAYLOAD",
            name="确认字段产品",
            product_domain="自制设备",
        )
        material = ProductArchiveBaseBomMaterial.objects.create(
            material_code="CONFIRMATION-MATERIAL-003",
            material_name="确认字段物料",
            drawing_confirmed=True,
            drawing_confirmed_at=timezone.now(),
            drawing_confirmed_by="U-CONFIRM",
            drawing_confirmed_by_name="确认人员",
        )
        bom = ProductArchiveStandardBom.objects.create(product=product)
        ProductArchiveStandardBomNode.objects.create(
            bom=bom,
            material=material,
            node_type=ProductArchiveStandardBomNode.NODE_PART,
            quantity="1",
        )

        response = views.standard_bom(self.factory.get(
            "/api/product-archive/standard-bom/",
            {"productId": product.pk},
        ))
        payload = self.response_json(response)
        self.assertEqual(response.status_code, 200)
        node = payload["item"]["treeRows"][0]
        self.assertTrue(node["drawingConfirmed"])
        self.assertEqual(node["drawingConfirmedBy"], "确认人员")
