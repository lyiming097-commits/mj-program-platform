from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

from django.utils import timezone

from .base import ProcurementTests, configure_category_purchaser
from ..attachments.models import Attachment, AttachmentLink
from ..catalogs.models import Supplier, SupplierLedgerProfile
from ..demands.models import DemandDocument
from ..reminders.models import ReminderTask
from ..settings.models import ProcurementNodePlan
from ..settings.resolver import merge_data
from ..settings.timing import enter_node, timeliness
from ..settlement.models import ExpenseAllocation, InputInvoice, InvoiceAllocation
from ..tasks.models import ProcurementTask


class SettingsRulesTests(ProcurementTests):
    def configure(self, changes, ledger=None):
        item = self.api("get", "settings/global")["item"]
        data = merge_data(item["data"], changes)
        return self.api("put", "settings/global", {"expectedVersion": item["rowVersion"], "data": data})

    def common(self, transform):
        item = self.api("get", "settings/global")["item"]
        transform(item["data"])
        return self.api("put", "settings/global", {"expectedVersion": item["rowVersion"], "data": item["data"]})

    def expense(self, amount="100"):
        return self.api("post", "settlement/expenses", {"operationId": str(uuid4()), "ledgerId": str(self.ledger.pk),
            "category": "运输费用", "issuerName": "物流公司", "payeeName": "物流公司", "amount": amount,
            "registeredDate": timezone.localdate().isoformat()}, status=201)["item"]

    def invoice(self, amount="100", **kwargs):
        return self.api("post", "settlement/invoices", {"operationId": str(uuid4()), "ledgerId": str(self.ledger.pk),
            "invoiceNumber": str(uuid4()), "issuerName": self.profile.supplier.name,
            "invoiceType": "增值税专用发票", "invoiceDate": timezone.localdate().isoformat(),
            "purpose": "goods", "totalAmount": amount, **kwargs}, status=201)["item"]

    def allocate(self, expense, items, status=201, operation=None):
        return self.api("post", f"settlement/expenses/{expense['id']}/allocations", {
            "operationId": operation or str(uuid4()), "expectedVersion": expense["version"], "items": items}, status=status)

    def original(self, invoice):
        attachment = Attachment.objects.create(ledger=self.ledger, storage_key=str(uuid4()), filename="原件.pdf", size=1,
            sha256="a" * 64, created_by_user_id="buyer")
        AttachmentLink.objects.create(ledger=self.ledger, attachment=attachment, object_type="invoice",
            object_id=invoice["id"], created_by_user_id="buyer")

    def test_dynamic_options_and_template_freeze_keep_historical_values(self):
        doc = self.demand(demandType="临时采购")
        snapshot = DemandDocument.objects.get(pk=doc["id"]).detail_template_snapshot
        def change(data):
            next(row for row in data["options"]["demandTypes"] if row["label"] == "临时采购")["enabled"] = False
            data["options"]["materialTypes"].append({"id": "new", "label": "新增分类", "enabled": True})
        self.common(change)
        edited = self.api("put", f"demands/{doc['id']}", self.demand_payload(demandType="临时采购", expectedVersion=doc["version"]))
        self.assertEqual(DemandDocument.objects.get(pk=edited["item"]["id"]).detail_template_snapshot, snapshot)
        self.api("post", "demands", self.demand_payload(demandType="临时采购"), status=400)
        new = self.demand(materialType="新增分类")
        self.assertEqual(DemandDocument.objects.get(pk=new["id"]).detail_template_snapshot["name"], "标准采购明细")

    def test_effective_assignment_is_isolated_and_approved_snapshot_is_retained(self):
        configure_category_purchaser(self.item.series, "buyer2")
        first = self.task(self.demand()["taskIds"][0])
        other = self.task(self.demand(ledgerId=str(self.other.pk))["taskIds"][0])
        self.assertEqual(first["intakeSeries"][0]["defaultPurchaserUserId"], "buyer2")
        self.assertEqual(other["intakeSeries"][0]["defaultPurchaserUserId"], "buyer2")
        first = self.api("post", f"tasks/{first['id']}/review", {"expectedVersion": first["version"],
        "sourceSignature": first["sourceSignature"], "decision": "approve", "ownerUserId": "handler", "assignments": [
                {"productId": row["id"], "purchaserUserId": "buyer2"} for row in first["products"]]})["item"]
        self.configure({})
        accepted = self.api("post", f"tasks/{first['id']}/receive", {"expectedVersion": first["version"],
            "sourceSignature": first["sourceSignature"], "ownerUserId": "handler", "confirmedDeliveryDate": self.due}, user="buyer2")["item"]
        self.assertEqual(accepted["assignments"][0]["purchaserUserId"], "buyer2")

    def test_dates_are_frozen_at_real_events_and_reads_do_not_invent_history(self):
        self.configure({"workflow": {"nodeDays": {"approval": 0}, "targetDateRules": {"departmentReserveDays": 0}}})
        task = self.task(self.demand()["taskIds"][0])
        self.assertEqual(task["procurementTargetDate"], self.due)
        plan = next(row for row in task["nodePlans"] if row["nodeKey"] == "approval")
        self.assertEqual(plan["standardDays"], 0)
        self.assertEqual(plan["dueDate"], (timezone.localdate() - timedelta(days=11)).isoformat())
        self.configure({"workflow": {"nodeDays": {"approval": 10}, "targetDateRules": {"departmentReserveDays": 4}}})
        self.assertEqual(self.task(task["id"])["nodePlans"], task["nodePlans"])
        obj = ProcurementTask.objects.get(pk=task["id"])
        old = enter_node(obj, "approval", self.ctx("manager"), cycle="1")
        self.assertEqual(str(old.pk), plan["id"])
        new = self.task(self.demand()["taskIds"][0])
        self.assertEqual(new["procurementTargetDate"], (timezone.localdate() + timedelta(days=3)).isoformat())
        ProcurementNodePlan.objects.filter(object_id=obj.pk).delete()
        self.assertEqual(self.task(task["id"])["nodePlans"], [])
        self.assertEqual(ReminderTask.objects.count(), 0)

    def test_reminder_boundaries_include_grace_and_exclude_completed_cancelled_and_undated(self):
        self.configure({"workflow": {"reminderRules": {"dueSoonDays": 2, "overdueGraceDays": 1}}})
        today = timezone.localdate()
        for offset, expected in [(3, "normal"), (2, "dueSoon"), (0, "dueSoon"), (-1, "grace"), (-2, "overdue")]:
            self.assertEqual(timeliness(today + timedelta(days=offset), self.ledger.pk)["status"], expected)
        self.assertEqual(timeliness(None, self.ledger.pk)["status"], "none")
        self.assertEqual(timeliness(today - timedelta(days=8), self.ledger.pk, completed=True)["status"], "none")
        task = self.task(self.demand()["taskIds"][0])
        ProcurementTask.objects.filter(pk=task["id"]).update(status="cancelled")
        self.assertEqual(self.task(task["id"])["timeliness"]["status"], "none")

    def test_supplier_exact_matching_detects_conflicts_and_uses_stable_status(self):
        supplier = self.profile.supplier
        supplier.tax_number = "TAX-1"
        supplier.save()
        second = Supplier.objects.create(code="SECOND-SUPPLIER", name=supplier.name, tax_number="TAX-2", created_by_user_id="manager")
        SupplierLedgerProfile.objects.create(ledger=self.ledger, supplier=second, created_by_user_id="manager")
        path = f"catalogs/suppliers?match=exact&ledgerId={self.ledger.pk}"
        self.assertEqual(self.api("get", path + f"&code={supplier.code}")["matchStatus"], "matched")
        self.assertEqual(self.api("get", path + f"&name={supplier.name}")["matchStatus"], "ambiguous")
        self.assertEqual(self.api("get", path + f"&code={supplier.code}&taxNumber=TAX-2")["matchStatus"], "ambiguous")
        self.common(lambda data: data["supplier"]["statuses"][0].update(label="正常合作"))
        self.assertEqual(self.api("get", path + f"&code={supplier.code}")["matchStatus"], "matched")
        self.profile.cooperation_status_key = "supplier-status-3"
        self.profile.save()
        self.assertEqual(self.api("get", path + f"&code={supplier.code}")["matchStatus"], "unmatched")
        self.common(lambda data: data["supplier"]["matching"].update(requireActiveSupplier=False))
        self.assertEqual(self.api("get", path + f"&code={supplier.code}")["matchStatus"], "matched")

    def test_expense_allows_batches_and_replays_without_retired_switches(self):
        from ..settings.models import GlobalProcurementSettings
        row = GlobalProcurementSettings.objects.get(key="global")
        row.data["finance"] = {"allowExpenseMultipleAllocation": False}
        row.save()
        orders = [self.purchase(), self.purchase()]
        expense = self.expense()
        items = [{"purchaseOrderId": row["id"], "amount": "30.00"} for row in orders]
        operation = str(uuid4())
        first = self.allocate(expense, items, operation=operation)["item"]
        self.assertEqual(len(first["items"]), 2)
        self.assertEqual(self.allocate(expense, items, operation=operation)["item"], first)
        self.assertEqual(ExpenseAllocation.objects.count(), 2)
        self.allocate({**expense, "version": first["version"]}, [items[0]])
        self.assertEqual(ExpenseAllocation.objects.count(), 3)

    def test_invalid_or_over_capacity_expense_batch_rolls_back_every_entry(self):
        order = self.purchase()
        expense = self.expense()
        for items, status in [([
            {"purchaseOrderId": order["id"], "amount": "60"},
            {"purchaseOrderId": str(uuid4()), "amount": "40"}], 404), ([
            {"purchaseOrderId": order["id"], "amount": "60"},
            {"purchaseOrderId": self.purchase()["id"], "amount": "50"}], 400)]:
            self.allocate(expense, items, status=status)
            self.assertEqual(ExpenseAllocation.objects.count(), 0)

    def test_invoice_partial_matches_work_without_retired_switches(self):
        order = self.purchase()
        total = sum(Decimal(row["lineAmount"]) for row in order["lines"])
        invoice = self.invoice(str(total))
        from ..settings.models import GlobalProcurementSettings
        row = GlobalProcurementSettings.objects.get(key="global")
        row.data["finance"] = {"allowInvoicePartialMatch": False}
        row.save()
        path = f"settlement/invoices/{invoice['id']}/allocations"
        self.api("post", path, {"operationId": str(uuid4()), "purchaseOrderId": order["id"], "amount": "1"}, status=201)
        allocation = self.api("post", path, {"operationId": str(uuid4()), "purchaseOrderId": order["id"], "amount": str(total - 1)}, status=201)["item"]
        self.original(invoice)
        verified = self.api("post", f"settlement/invoices/{invoice['id']}/review", {"operationId": str(uuid4()),
            "expectedVersion": allocation["version"], "result": "verified"}, user="finance")
        self.assertEqual(verified["item"]["status"], "verified")
        self.assertEqual(InvoiceAllocation.objects.count(), 2)

    def test_supplier_required_is_checked_at_invoice_review_and_expense_purpose_is_fixed(self):
        self.purchase()
        expense = self.expense()
        invoice = self.invoice(issuerName="无法匹配", purpose="expense")
        allocation = self.api("post", f"settlement/invoices/{invoice['id']}/allocations", {"operationId": str(uuid4()),
            "expenseId": expense["id"], "amount": "100"}, status=201)["item"]
        self.original(invoice)
        path = f"settlement/invoices/{invoice['id']}/review"
        error = self.api("post", path, {"operationId": str(uuid4()), "result": "verified"}, user="finance", status=400)
        self.assertEqual(error["code"], "INVOICE_SUPPLIER_REQUIRED")
        from ..settings.models import GlobalProcurementSettings
        row = GlobalProcurementSettings.objects.get(key="global")
        row.data["finance"] = {"requireSupplierForInvoice": False}
        row.save()
        error = self.api("post", path, {"operationId": str(uuid4()), "expectedVersion": allocation["version"], "result": "verified"}, user="finance", status=400)
        self.assertEqual(error["code"], "INVOICE_SUPPLIER_REQUIRED")
        self.assertNotEqual(InputInvoice.objects.get(pk=invoice["id"]).status, "verified")
