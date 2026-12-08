from decimal import Decimal
from unittest.mock import patch

from django.urls import resolve

from ..bom.models import BomRun, BomRunLine
from ..bom.product_archive_client import ProductArchiveSnapshot
from ..catalogs.models import Item
from ..tasks.models import ProcurementTask, TaskProduct
from .base import ProcurementTests


class BomManagementTests(ProcurementTests):
    def setUp(self):
        super().setUp()
        self.material = Item.objects.create(
            code="0002-01",
            name="测试螺丝",
            model="M4",
            unit="个",
            kind="material",
            default_supply="buy",
            created_by_user_id="manager",
        )
        self.archive_product = {
            "id": 1001,
            "kingdeeCode": self.item.code,
            "name": self.item.name,
            "shortName": self.item.name,
            "model": self.item.model,
            "unit": self.item.unit,
            "productDomain": "自制设备",
        }
        self.archive_bom = {
            "productId": 1001,
            "revision": "2026-10-27T01:00:00+00:00",
            "nodeCount": 1,
            "treeRows": [{
                "id": 9001,
                "materialId": 101,
                "materialCode": self.material.code,
                "materialName": self.material.name,
                "materialSpec": self.material.model,
                "unit": self.material.unit,
                "materialCategory": "标准件",
                "supplyType": "外购",
                "quantity": "0.00025",
                "extendedQuantity": "0.00025",
                "pathText": self.material.name,
                "children": [],
            }],
        }
        self.bom_response = ProductArchiveSnapshot({
            "ok": True,
            "items": [{"product": self.archive_product, "bom": self.archive_bom}],
            "total": 1,
        }, "fresh")
        self.products_response = ProductArchiveSnapshot({
            "ok": True,
            "items": [self.archive_product],
            "total": 1,
            "page": 1,
            "pageSize": 30,
        }, "fresh")
        self.bom_patch = patch(
            "procurement_management_api.bom.product_archive_client.ProductArchiveClient.get_boms",
            return_value=self.bom_response,
        )
        self.products_patch = patch(
            "procurement_management_api.bom.product_archive_client.ProductArchiveClient.list_products",
            return_value=self.products_response,
        )
        self.bom_mock = self.bom_patch.start()
        self.products_mock = self.products_patch.start()
        self.addCleanup(self.bom_patch.stop)
        self.addCleanup(self.products_patch.stop)
        from .test_material_sync import material
        from ..material_sync.writer import apply_materials
        apply_materials([material(101, materialCode=self.material.code, materialName=self.material.name, materialSpec=self.material.model, unit=self.material.unit)])

    def test_products_detail_and_decimal_projection(self):
        result = self.api(
            "get",
            f"bom-management/products?ledgerId={self.ledger.pk}&category=自制设备&pageSize=100",
        )
        row = next(item for item in result["items"] if item["id"] == "1001")
        self.assertEqual(row["maintenanceStatus"], "maintained")
        self.assertEqual(result["summary"]["maintained"], 1)
        detail = self.api(
            "get",
            f"bom-management/products/1001?ledgerId={self.ledger.pk}",
        )["item"]
        self.assertEqual(detail["source"]["revision"], self.archive_bom["revision"])
        self.assertEqual(detail["lines"][0]["basicQuantity"], "0.00025")
        self.assertEqual(detail["lines"][0]["itemCode"], "0002-01")

    def test_list_marks_stale_bom_cache_even_when_product_page_is_fresh(self):
        self.bom_mock.return_value = ProductArchiveSnapshot(
            self.bom_response.payload,
            "stale",
        )

        result = self.api(
            "get",
            f"bom-management/products?ledgerId={self.ledger.pk}",
        )

        self.assertEqual(result["cacheStatus"], "stale")
        self.assertTrue(result["stale"])
        self.assertEqual(result["items"][0]["cacheStatus"], "stale")

    def test_detail_reports_materials_missing_from_the_procurement_catalog(self):
        missing_row = {
            **self.archive_bom["treeRows"][0],
            "id": 9002,
            "materialId": 102,
            "materialCode": "MISSING-ITEM",
            "unit": "套",
        }
        archive_bom = {
            **self.archive_bom,
            "nodeCount": 2,
            "treeRows": [*self.archive_bom["treeRows"], missing_row],
        }
        self.bom_mock.return_value = ProductArchiveSnapshot({
            **self.bom_response.payload,
            "items": [{"product": self.archive_product, "bom": archive_bom}],
        }, "fresh")

        detail = self.api("get", "bom-management/products/1001")["item"]

        issue = next(item for item in detail["qualityIssues"] if item["code"] == "MATERIAL_SYNC_PENDING")
        self.assertEqual(issue["lineNo"], 2)
        self.assertIn("MISSING-ITEM", issue["message"])

    def test_product_history_and_export_are_read_only(self):
        task = ProcurementTask.objects.create(
            ledger=self.ledger,
            number="TASK-BOM-1",
            title="测试 BOM 拆料任务",
            created_by_user_id="manager",
        )
        task_product = TaskProduct.objects.create(
            ledger=self.ledger,
            task=task,
            line_no=1,
            item=self.item,
            item_code=self.item.code,
            item_name=self.item.name,
            unit=self.item.unit,
            quantity=Decimal("2"),
            created_by_user_id="manager",
        )
        run = BomRun.objects.create(
            ledger=self.ledger,
            task_product=task_product,
            run_no=1,
            source_signature="run-signature",
            product_quantity=Decimal("2"),
            source_product_archive_id=1001,
            source_product_code=self.item.code,
            source_bom_revision=self.archive_bom["revision"],
            bom_source_snapshot={"source": "product-archive"},
            source_cache_status="fresh",
            created_by_user_id="manager",
        )
        BomRunLine.objects.create(
            ledger=self.ledger,
            run=run,
            line_no=1,
            source_node_id="9001",
            source_level_path="1",
            source_snapshot={"sourceNodeId": "9001"},
            item=self.material,
            item_code=self.material.code,
            item_name=self.material.name,
            unit=self.material.unit,
            quantity=Decimal("0.0005"),
            source_type="buy",
            suggested_action="purchase",
            created_by_user_id="manager",
        )
        detail = self.api("get", "bom-management/products/1001") ["item"]
        self.assertEqual(detail["history"][0]["id"], str(run.pk))
        request = self.factory.get(
            "/api/procurement-management/bom-management/products/1001/export",
            {"ledgerId": str(self.ledger.pk)},
        )
        request.auth_user_id = "manager"
        request.auth_user_name = "manager"
        request.auth_actor_user_id = "manager"
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = False
        match = resolve(request.path)
        response = match.func(request, **match.kwargs)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.content.startswith("\ufeff".encode("utf-8")))
        self.assertIn("0002-01".encode("utf-8"), response.content)
        self.assertEqual(BomRun.objects.get(pk=run.pk).source_signature, "run-signature")

    def test_user_without_procurement_role_cannot_read_catalog(self):
        self.api(
            "get",
            f"bom-management/products?ledgerId={self.ledger.pk}",
            user="outsider",
            status=403,
        )
