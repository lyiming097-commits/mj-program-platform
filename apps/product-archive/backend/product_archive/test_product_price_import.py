from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from openpyxl import Workbook

from . import views
from .models import ProductArchiveProduct


class ProductPriceImportCommandTests(TestCase):
    headers = [
        "金蝶代码D",
        "A0系数",
        "A1系数",
        "业务员系数",
        "经销商系数",
        "预算系数",
        "市场参考系数",
        "BOM价格",
        "A1手工价",
        "BOM链接",
        "成本说明",
    ]

    def make_workbook(self, rows):
        workbook = Workbook()
        worksheet = workbook.active
        worksheet.title = "数据"
        worksheet.append(self.headers)
        for row in rows:
            worksheet.append(row)
        directory = TemporaryDirectory()
        path = Path(directory.name) / "product-list.xlsx"
        workbook.save(path)
        return directory, path

    def setUp(self):
        views.upsert_product({
            "kingdeeCode": "K-PRICE-1",
            "name": "价格产品一",
            "productDomain": "自制设备",
            "priceInfo": {
                "a1Approved": 88,
                "salespersonApproved": 99,
                "dealerApproved": 0,
                "a0Auto": 777,
            },
        })
        views.upsert_product({
            "kingdeeCode": "K-PRICE-2",
            "name": "价格产品二",
            "productDomain": "自制设备",
        })
        # These rows emulate products created before global factor defaults
        # existed, so the fill-empty import behavior remains covered.
        first = ProductArchiveProduct.objects.get(kingdee_code="K-PRICE-1")
        first.payload = {**first.payload, "priceInfo": {"a1Approved": 88}}
        first.save(update_fields=["payload", "updated_at"])
        second = ProductArchiveProduct.objects.get(kingdee_code="K-PRICE-2")
        second.payload = {key: value for key, value in second.payload.items() if key != "priceInfo"}
        second.save(update_fields=["payload", "updated_at"])

    def test_preview_does_not_write_and_confirm_only_fills_empty_values(self):
        directory, path = self.make_workbook([
            [
                "K-PRICE-1", 0, 0.8, 0.75, 0.7, 0.65, 0.6,
                120, 140, "https://example.com/bom", "成本说明一",
            ],
            [
                "K-PRICE-2", 0.2, 0.9, 0.85, 0.8, 0.75, 0.7,
                220, 240, "https://example.com/bom-2", "成本\n说明二",
            ],
            [
                "NOT-IN-ARCHIVE", 0.3, None, None, None, None, None,
                10, 12, "https://example.com/skip", "跳过",
            ],
        ])
        try:
            preview_output = StringIO()
            call_command("import_product_price_list", str(path), stdout=preview_output)
            self.assertIn("未匹配 1 个", preview_output.getvalue())
            self.assertEqual(ProductArchiveProduct.objects.get(kingdee_code="K-PRICE-1").payload["priceInfo"].get("bomPrice"), None)

            call_command(
                "import_product_price_list",
                str(path),
                "--confirm",
                "--operator-id",
                "test-import",
                stdout=StringIO(),
            )
        finally:
            directory.cleanup()

        first = ProductArchiveProduct.objects.get(kingdee_code="K-PRICE-1").payload["priceInfo"]
        second = ProductArchiveProduct.objects.get(kingdee_code="K-PRICE-2").payload["priceInfo"]
        self.assertEqual(first["a0Factor"], 0)
        self.assertEqual(first["bomPrice"], 120)
        self.assertEqual(first["a1Approved"], 88)
        self.assertEqual(first["budgetFactor"], 0.65)
        self.assertTrue({"a0Approved", "salespersonApproved", "dealerApproved", "marketApproved"}.isdisjoint(first))
        self.assertNotIn("a0Auto", first)
        self.assertEqual(first["bomLink"], "https://example.com/bom")
        self.assertEqual(first["costDescription"], "成本说明一")
        self.assertEqual(second["a1Approved"], 240)
        self.assertEqual(second["budgetFactor"], 0.75)
        self.assertEqual(second["salespersonFactor"], 0.85)
        self.assertEqual(second["costDescription"], "成本\n说明二")

    def test_invalid_bom_link_stops_before_writing(self):
        directory, path = self.make_workbook([
            [
                "K-PRICE-1", 0.1, None, None, None, None, None,
                100, None, "http://127.0.0.1/internal", "不应写入",
            ],
        ])
        try:
            with self.assertRaises(CommandError):
                call_command("import_product_price_list", str(path), "--confirm", stdout=StringIO())
        finally:
            directory.cleanup()
        price_info = ProductArchiveProduct.objects.get(kingdee_code="K-PRICE-1").payload.get("priceInfo", {})
        self.assertNotIn("a0Factor", price_info)
        self.assertNotIn("bomPrice", price_info)

    def test_not_provided_bom_link_is_imported_as_an_explicit_value(self):
        directory, path = self.make_workbook([
            [
                "K-PRICE-1", None, None, None, None, None, None,
                None, None, views.PRODUCT_RESOURCE_NOT_PROVIDED, None,
            ],
        ])
        try:
            call_command(
                "import_product_price_list",
                str(path),
                "--confirm",
                "--operator-id",
                "test-import",
                stdout=StringIO(),
            )
        finally:
            directory.cleanup()

        price_info = ProductArchiveProduct.objects.get(kingdee_code="K-PRICE-1").payload["priceInfo"]
        self.assertEqual(price_info["bomLink"], views.PRODUCT_RESOURCE_NOT_PROVIDED)
