"""Exercise the additive seed through real BOM, contract and settlement commands."""
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.utils import timezone

from . import test_development_rebuild as fixtures
from ..attachments.models import Attachment, AttachmentLink
from ..catalogs.models import Item, Supplier
from ..development_data.full_cycle.sources import sync_materials
from ..development_data.outsourcing import runner
from ..development_data.outsourcing.runner import record_ids as records
from ..development_data.scenarios.common import Scenarios
from ..purchases.models import PurchaseOrder
from ..settings.models import GlobalProcurementSettings
from ..settlement import services as settlement
from ..settlement.models import InputInvoice, PaymentRequest
from ..tasks.models import ProcurementTask
from ..warehouse.models import WarehouseFeedback
from ..warehouse.collaboration_models import WarehousePublication


@override_settings(DEBUG=True)
class OutsourcingScenarioTests(TestCase):
    get_materials = fixtures.DevelopmentCaseTests.get_materials

    def setUp(self):
        fixtures.DevelopmentCaseTests.setUp(self)
        # Authoritative API fixture: eight independent outsourcing assemblies,
        # each consuming an ordinary purchased component, as in the live BOM.
        for index in range(8):
            material = {**self.materials[0], "id": 201 + index,
                "materialCode": f"OUT-{index + 1:02d}", "materialName": f"委外部件{index + 1}", "supplyType": "委外"}
            self.materials.append(material)
            self.bom["treeRows"].append({**material, "id": 3000 + index,
                "materialId": material["id"], "quantity": "2", "extendedQuantity": "2", "children": [
                    {**self.materials[0], "id": 4000 + index, "materialId": 101,
                     "quantity": "1", "extendedQuantity": "2", "children": []}]})
        self.bom["nodeCount"] += 16
        self.source = runner.source()
        sync_materials(self.source)
        self.source["departments"] = [{"deptId": "existing-department", "name": "现有部门"}]
        source_patch = patch.object(runner, "source", return_value=self.source)
        source_patch.start()
        self.addCleanup(source_patch.stop)

    def object(self, report, key, model):
        return model.objects.get(pk=next(row["id"] for row in report["scenarios"] if row["key"] == key))

    def test_preview_and_late_failure_leave_no_records_configuration_or_files(self):
        before = records()
        config = GlobalProcurementSettings.objects.get().data
        report = runner.prepare()
        self.assertFalse(report["applied"])
        self.assertEqual(len(report["owned"]["procurementTasks"]), 27)
        self.assertEqual(records(), before)
        self.assertEqual(GlobalProcurementSettings.objects.get().data, config)
        self.assertFalse(runner.manifest())
        self.assertFalse(list(Path(self.media.name).rglob("content")))
        with patch.object(runner.expenses, "prepare", side_effect=ValueError("last stage failed")):
            with self.assertRaisesMessage(ValueError, "last stage failed"):
                runner.prepare(apply=True)
        self.assertEqual(records(), before)
        self.assertFalse(runner.manifest())
        self.assertFalse(list(Path(self.media.name).rglob("content")))

    def test_apply_covers_contracts_and_finance_and_replay_preserves_manual_work(self):
        unrelated = Supplier.objects.create(code="HUMAN", name="人工资料", created_by_user_id="human")
        legacy = Scenarios(self.source, runner.contexts(self.source), runner.configured_series(self.source),
            Item.objects.get(code=self.source["product"]["kingdeeCode"]))
        old_task = legacy.task("draft-single", "已有操作场景")
        old_note = old_task.note
        before = records()
        report = runner.prepare(apply=True)
        task = self.object(report, "draft-single", ProcurementTask)
        task.note = "人工办理保留"
        task.save()
        after = records()
        self.assertTrue(runner.prepare(apply=True)["replayed"])
        self.assertEqual(records(), after)
        task.refresh_from_db()
        self.assertEqual(task.note, "人工办理保留")
        self.assertTrue(Supplier.objects.filter(pk=unrelated.pk).exists())
        old_task.refresh_from_db()
        self.assertEqual(old_task.note, old_note)
        self.assertNotEqual(old_task.pk, task.pk)
        for table, ids in before.items():
            self.assertTrue(set(ids) <= set(after[table]))
        orders = PurchaseOrder.objects.filter(pk__in=report["owned"]["purchaseOrders"])
        self.assertEqual(orders.count(), 27)
        self.assertEqual(set(orders.values_list("kind", flat=True)), {"outsource"})
        self.assertTrue({"draft", "pending", "returned", "approved", "ordered"}
            <= set(orders.values_list("status", flat=True)))
        generated = self.object(report, "generated:order", PurchaseOrder)
        self.assertEqual(generated.status, "draft")
        self.assertTrue(generated.generated_contract_id)
        revised = self.object(report, "revised:order", PurchaseOrder)
        self.assertEqual(revised.status, "pending")
        self.assertEqual(revised.contract_versions.count(), 2)
        self.assertEqual(set(revised.reviews.values_list("status", flat=True)), {"returned", "pending"})
        self.assertEqual(self.object(report, "draft-long:order", PurchaseOrder).lines.count(), 8)
        late = self.object(report, "late:order", PurchaseOrder)
        self.assertLess(late.required_date, timezone.localdate())
        self.assertEqual(late.followups.count(), 2)
        for order in orders:
            for line in order.lines.select_related("item", "disposition__bom_run_line"):
                self.assertTrue(line.item.code.startswith("OUT-"))
                self.assertEqual(line.disposition.action, "outsource")
                self.assertEqual(line.disposition.bom_run_line.source_type, "outsource")
            publications = WarehousePublication.objects.filter(order=order)
            if order.status == "ordered":
                self.assertTrue(order.ordered_contract_id)
                self.assertTrue(order.reviews.filter(status="approved", contract=order.ordered_contract).exists())
                self.assertEqual(set(publications.get().line_ids), set(map(str, order.lines.values_list("pk", flat=True))))
            else:
                self.assertFalse(publications.exists())
        self.assertFalse(WarehouseFeedback.objects.exists())
        invoices = InputInvoice.objects.filter(pk__in=report["owned"]["inputInvoices"])
        self.assertEqual(invoices.count(), 15)
        self.assertEqual(set(invoices.values_list("status", flat=True)), {"pending", "verified", "rejected", "void"})
        for row in invoices.filter(status="verified"):
            self.assertEqual(sum(row.allocations.values_list("amount", flat=True)), row.total_amount)
            self.assertTrue(AttachmentLink.objects.filter(object_id=row.pk).exists())
        self.assertTrue(all(Path(self.media.name, row.storage_key).exists() for row in Attachment.objects.all()))
        for key in ("prepay-pool", "prepay-paid"):
            request = self.object(report, "payment-" + key + ":request", PaymentRequest)
            order = request.lines.get().purchase_order
            self.assertEqual(request.amount, settlement.money(settlement.contract_total(order) * Decimal("0.30")))
            self.assertEqual(order.settlement_policies.get().maturity_basis, "accepted")
            self.assertEqual(Decimal(settlement.summary(order)["qualified"]), 0)
        partial = self.object(report, "payment-partial:request", PaymentRequest)
        self.assertEqual(partial.status, "partial")
        self.assertEqual(sum(partial.transactions.values_list("amount", flat=True)), partial.amount / 2)
        later = self.object(report, "payment-invoice-later:request", PaymentRequest)
        self.assertTrue(later.invoice_required_later)
        self.assertTrue(later.invoice_owner_user_id)
        refund_order = self.object(report, "payment-refund:order", PurchaseOrder)
        self.assertGreater(Decimal(settlement.summary(refund_order)["refund"]), 0)
        self.assertTrue(refund_order.supplier_refunds.exists())
        self.assertFalse(runner.verify()["missing"])

    def test_production_and_missing_outsource_materials_fail_without_writes(self):
        before = records()
        with override_settings(DEBUG=False), self.assertRaises(CommandError):
            runner.prepare(apply=True)
        self.source["rows"] = [row for row in self.source["rows"] if row["supplyType"] != "委外"]
        with self.assertRaisesMessage(CommandError, "没有已同步的有效委外物料"):
            runner.prepare(apply=True)
        self.assertEqual(records(), before)
