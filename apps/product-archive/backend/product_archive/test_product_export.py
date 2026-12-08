import io

from django.test import TestCase
from openpyxl import load_workbook

from . import views
from .models import (
    ProductArchiveCategoryTree,
    ProductArchiveFieldPermissionGroup,
    ProductArchiveProduct,
)
from .test_support import AdminRequestFactory, set_business_identity


class ProductExportTests(TestCase):
    def setUp(self):
        self.factory = AdminRequestFactory()
        ProductArchiveCategoryTree.objects.create(
            key="default",
            items=[
                {"id": "DOMAIN-A", "name": "Domain A", "children": []},
                {"id": "DOMAIN-B", "name": "Domain B", "children": []},
            ],
        )

    @staticmethod
    def add_product(code, name, domain="Domain A", **payload):
        return ProductArchiveProduct.objects.create(
            kingdee_code=code,
            name=name,
            short_name=payload.pop("shortName", ""),
            model=payload.pop("model", ""),
            unit=payload.pop("unit", ""),
            product_domain=domain,
            level_two=payload.pop("levelTwo", ""),
            category=payload.pop("category", ""),
            payload=payload,
        )

    @staticmethod
    def workbook(response):
        return load_workbook(io.BytesIO(response.content))

    def test_export_uses_requested_field_order_and_all_filtered_rows(self):
        self.add_product("KD-002", "Target Beta", model="B")
        self.add_product("KD-001", "Target Alpha", model="A")
        self.add_product("KD-003", "Other", domain="Domain A")
        self.add_product("KD-004", "Target outside", domain="Domain B")

        response = views.products_export(self.factory.get(
            "/api/product-archive/products/export/",
            {
                "fields": "kingdeeCode,name,productDomain",
                "productDomain": "Domain A",
                "name": "Target",
                "page": 2,
                "pageSize": 1,
            },
        ))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["X-Product-Count"], "2")
        self.assertEqual(response["X-Product-Field-Count"], "3")
        self.assertEqual(response["Cache-Control"], "private, no-store")
        self.assertIn("%E4%BA%A7%E5%93%81%E6%A1%A3%E6%A1%88_Domain_A_", response["Content-Disposition"])
        sheet = self.workbook(response).active
        self.assertEqual([cell.value for cell in sheet[1]], ["金蝶代码", "产品名称", "产品域"])
        self.assertEqual(
            list(sheet.iter_rows(min_row=2, values_only=True)),
            [
                ("KD-001", "Target Alpha", "Domain A"),
                ("KD-002", "Target Beta", "Domain A"),
            ],
        )
        self.assertEqual(sheet.freeze_panes, "A2")
        self.assertEqual(sheet.auto_filter.ref, "A1:C3")

    def test_export_rejects_empty_unknown_and_module_fields(self):
        for fields in ("", "notAField", "imageData", "parameterInfo"):
            with self.subTest(fields=fields):
                response = views.products_export(self.factory.get(
                    "/api/product-archive/products/export/",
                    {"fields": fields},
                ))
                self.assertEqual(response.status_code, 400)

    def test_export_blocks_a_field_hidden_in_any_matching_domain(self):
        self.add_product("KD-A", "Allowed", domain="Domain A")
        self.add_product("KD-B", "Partially hidden", domain="Domain B")
        field_keys = views.product_field_keys()
        hidden = {key: "hidden" for key in field_keys}
        domain_a = {**hidden, "name": "readonly", "kingdeeCode": "readonly"}
        domain_b = {**hidden, "name": "readonly", "kingdeeCode": "hidden"}
        ProductArchiveFieldPermissionGroup.objects.create(
            name="Export reader",
            scopes={
                "employees": [{"id": "U-EXPORT", "name": "Export reader"}],
                "managedDomains": [
                    {"id": "DOMAIN-A", "name": "Domain A"},
                    {"id": "DOMAIN-B", "name": "Domain B"},
                ],
            },
            field_permissions={},
            payload={"domainFieldPermissions": {"Domain A": domain_a, "Domain B": domain_b}},
        )

        denied_request = set_business_identity(self.factory.get(
            "/api/product-archive/products/export/",
            {"fields": "name,kingdeeCode"},
        ), "U-EXPORT")
        denied = views.products_export(denied_request)
        self.assertEqual(denied.status_code, 403)
        self.assertIn("金蝶代码", denied.content.decode("utf-8"))

        allowed_request = set_business_identity(self.factory.get(
            "/api/product-archive/products/export/",
            {"fields": "name,kingdeeCode", "productDomain": "Domain A"},
        ), "U-EXPORT")
        allowed = views.products_export(allowed_request)
        self.assertEqual(allowed.status_code, 200)
        self.assertEqual(self.workbook(allowed).active["B2"].value, "KD-A")

    def test_export_neutralizes_spreadsheet_formulas_and_formats_dimensions(self):
        self.add_product(
            "KD-FORMULA",
            "=HYPERLINK(\"https://example.test\")",
            packageSize={
                "length": "100",
                "width": "50",
                "height": "20",
                "volumeM3": "0.1",
            },
        )
        response = views.products_export(self.factory.get(
            "/api/product-archive/products/export/",
            {"fields": "name,packageSize"},
        ))

        self.assertEqual(response.status_code, 200)
        row = list(self.workbook(response).active.iter_rows(min_row=2, max_row=2, values_only=True))[0]
        self.assertEqual(row[0], "'=HYPERLINK(\"https://example.test\")")
        self.assertEqual(row[1], "100 x 50 x 20 cm\n体积：0.1 m³")
