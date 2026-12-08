"""Preparation details expose the saved production plan without changing readiness."""
from decimal import Decimal

from .base import ProcurementTests
from .test_workshops import WorkshopFixtures
from ..tasks.flow_materials import material_executions


class TaskProductionLinksTests(WorkshopFixtures, ProcurementTests):
    def test_execution_detail_keeps_material_snapshot_and_extra_stock_plan(self):
        order, product = self.source()
        bom_line = order.disposition.bom_run_line
        bom_line.item_code = "BOM-SNAPSHOT-1"
        bom_line.item_name = "生产物料快照"
        bom_line.save()
        output = order.lines.get()
        output.quantity = Decimal("12.000001")
        output.completed_quantity = Decimal("7.123456")
        output.save()

        detail = self.api("get", f"tasks/{product.task_id}/execution-detail", user="buyer")["item"]
        execution = detail["taskFlow"]["materialExecutions"][0]
        self.assertEqual(execution["itemCode"], "BOM-SNAPSHOT-1")
        self.assertEqual(execution["itemName"], "生产物料快照")
        self.assertEqual(execution["unit"], "件")
        self.assertEqual(execution["productionQuantity"], "12.000001")
        self.assertEqual(execution["completedQuantity"], "7.123456")
        self.assertEqual(execution["productionCompletedQuantity"], "7.123456")
        self.assertEqual(execution["productionOrderIds"], [str(order.pk)])
        self.assertEqual(execution["productionLineIds"], [str(output.pk)])
        self.assertEqual(detail["productionOrders"][0]["number"], order.number)

    def test_cancelled_production_is_excluded_from_execution_plan(self):
        order, product = self.source()
        order.status = "cancelled"
        order.save()

        execution = material_executions(product.task)[0]
        self.assertEqual(Decimal(execution["productionQuantity"]), 0)
        self.assertEqual(execution["productionOrderIds"], [])
        self.assertEqual(execution["productionLineIds"], [])
        self.assertEqual(Decimal(execution["productionCompletedQuantity"]), 0)

    def test_outsource_receipts_do_not_increase_internal_production_completion(self):
        from uuid import uuid4
        from django.utils import timezone
        from ..bom.models import MaterialDisposition
        from ..purchases.models import PurchaseOrder, PurchaseOrderLine
        from ..warehouse.models import WarehouseFeedback

        order, product = self.source()
        output = order.lines.get()
        output.completed_quantity = Decimal("4.000001")
        output.save()
        disposition = MaterialDisposition.objects.create(ledger=self.ledger,
            bom_run_line=order.disposition.bom_run_line, source_key=str(uuid4()),
            action="outsource", quantity=6, created_by_user_id="manager")
        purchase = PurchaseOrder.objects.create(ledger=self.ledger, number="WW-TEST",
            kind="outsource", status="ordered", created_by_user_id="manager")
        line = PurchaseOrderLine.objects.create(ledger=self.ledger, order=purchase,
            line_no=1, disposition=disposition, item=self.item, item_name=self.item.name,
            unit="件", quantity=6, created_by_user_id="manager")
        WarehouseFeedback.objects.create(ledger=self.ledger, order_line=line,
            source_app="warehouse-management", external_id="WH-OUTSOURCE-TEST", source_revision=1,
            received_quantity=6, inspected_quantity=6, qualified_quantity=6,
            status="completed", as_of=timezone.now(), created_by_user_id="manager")

        execution = material_executions(product.task)[0]
        self.assertEqual(Decimal(execution["completedQuantity"]), Decimal("10.000001"))
        self.assertEqual(Decimal(execution["productionCompletedQuantity"]), Decimal("4.000001"))
        self.assertEqual(Decimal(execution["productionQuantity"]), 10)
