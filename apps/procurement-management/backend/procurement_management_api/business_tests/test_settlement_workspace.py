"""Prototype settlement workbench contracts, with isolated database facts."""
from decimal import Decimal
from uuid import uuid4
from django.utils import timezone
from .test_settlement import SettlementFixtureMixin
from django.test import TestCase
from ..settlement.models import (InputInvoice, InvoiceAllocation, PaymentInvoiceUsage,
                                 PaymentRequest, PurchaseExpense)


class SettlementWorkspaceTests(SettlementFixtureMixin, TestCase):
    def invoice_body(self, **extra):
        return {"operationId": str(uuid4()), "ledgerId": str(self.ledger.pk),
                "invoiceNumber": "WORKSPACE-INVOICE", "issuerName": "测试供应商", "invoiceType": "增值税专用发票",
                "invoiceDate": timezone.localdate().isoformat(), "purpose": "goods", "totalAmount": "500.00", **extra}

    def test_invoice_and_allocations_save_atomically_and_edit_with_version(self):
        body = self.invoice_body(allocations=[{"purchaseOrderId": str(self.order.pk), "amount": "500.00"}])
        created = self.api("post", "settlement/invoices", body, user="buyer", status=201)["item"]
        detail = self.api("get", f"settlement/invoices/{created['id']}", user="buyer")["item"]
        self.assertEqual(detail["materialStatus"], "missing_original")
        self.assertEqual(detail["allocations"][0]["purchaseNumber"], self.order.number)
        changed = self.api("put", f"settlement/invoices/{created['id']}", {
            **body, "operationId": str(uuid4()), "expectedVersion": int(detail["version"]),
            "allocations": [{"purchaseOrderId": str(self.order.pk), "amount": "300.00"}],
        }, user="buyer")["item"]
        self.assertGreater(int(changed["version"]), int(detail["version"]))
        self.assertEqual(InvoiceAllocation.objects.filter(invoice_id=created["id"]).count(), 1)
        self.assertEqual(InvoiceAllocation.objects.get(invoice_id=created["id"]).amount, Decimal("300.00"))
        self.api("put", f"settlement/invoices/{created['id']}", {
            **body, "operationId": str(uuid4()), "expectedVersion": int(detail["version"]),
        }, user="buyer", status=409)

    def test_bad_allocation_rolls_back_new_invoice_and_expense(self):
        self.api("post", "settlement/invoices", self.invoice_body(allocations=[{
            "purchaseOrderId": str(self.order.pk), "amount": "501.00",
        }]), user="buyer", status=400)
        self.assertFalse(InputInvoice.objects.filter(invoice_number="WORKSPACE-INVOICE").exists())
        before = PurchaseExpense.objects.count()
        self.api("post", "settlement/expenses", {
            "operationId": str(uuid4()), "ledgerId": str(self.ledger.pk), "category": "运输费用",
            "issuerName": "测试供应商", "payeeName": "测试供应商", "amount": "100.00",
            "registeredDate": timezone.localdate().isoformat(),
            "allocations": [{"purchaseOrderId": str(self.order.pk), "amount": "101.00"}],
        }, user="buyer", status=400)
        self.assertEqual(PurchaseExpense.objects.count(), before)

    def test_purchase_detail_and_metrics_use_server_balances(self):
        result = self.api("get", f"settlement/purchases/{self.order.pk}", user="finance")["item"]
        self.assertEqual(result["summary"]["unpaid"], "1000.00")
        self.assertEqual(result["summary"]["quantity"], "0.00")
        self.assertIn("returnCandidates", result)
        overview = self.api("get", f"settlement/overview?ledgerId={self.ledger.pk}", user="finance")["summary"]
        self.assertEqual(overview["unpaid"], "1000.00")
        self.assertEqual(overview["pendingCount"], 0)

    def test_provide_invoice_evidence_accepts_incremental_batches(self):
        row = PaymentRequest.objects.create(ledger=self.ledger, number="WORKSPACE-REQUEST", kind="goods",
            purchase_order=self.order, supplier_name="测试供应商", payee_name="测试供应商", bank_account="62220000",
            amount=Decimal("500.00"),flow_version=3, status="pool", scenario="payable", requested_date=timezone.localdate(),
            expected_payment_date=timezone.localdate(), payment_method="银行转账", requester_user_id="buyer", created_by_user_id="buyer")
        from ..settlement.models import PaymentRequestLine
        PaymentRequestLine.objects.create(ledger=self.ledger, request=row, line_no=1, purchase_order=self.order,
            amount=Decimal("500.00"), created_by_user_id="buyer")
        invoice = InputInvoice.objects.create(ledger=self.ledger, invoice_number="EVIDENCE", issuer_name="测试供应商",
            invoice_date=timezone.localdate(), invoice_type="增值税专用发票", purpose="goods", total_amount=500,
            status="verified", created_by_user_id="buyer")
        from ..attachments.models import Attachment, AttachmentLink
        original = Attachment.objects.create(ledger=self.ledger, storage_key="test/evidence.pdf", filename="evidence.pdf",
            size=1, sha256="b" * 64, created_by_user_id="buyer")
        AttachmentLink.objects.create(ledger=self.ledger, attachment=original, object_type="invoice",
            object_id=invoice.pk, created_by_user_id="buyer")
        link = InvoiceAllocation.objects.create(ledger=self.ledger, invoice=invoice, purchase_order=self.order,
            amount=500, matched_by_user_id="buyer", created_by_user_id="buyer")
        def body(amount):
            return {"operationId": str(uuid4()),"flowVersion":3, "expectedVersion":PaymentRequest.objects.get(pk=row.pk).row_version, "invoiceUsages": [{
                "invoiceAllocationId": str(link.pk), "requestLineNo": 1, "amount": amount}]}
        self.api("post", f"settlement/requests/{row.pk}/invoices", body("200.00"), user="buyer")
        self.assertEqual(row.invoice_usages.get().amount,Decimal("200"))
        self.api("post", f"settlement/requests/{row.pk}/invoices", body("300.00"), user="buyer")
        detail = self.api("get", f"settlement/requests/{row.pk}", user="buyer")["item"]
        self.assertTrue(detail["invoiceComplete"])
        self.assertEqual(detail["remainingAmount"], "500.00")
        self.assertEqual(detail["history"][0]["action"], "提交申请")
        self.assertTrue(any(event["action"] == "提供 / 补发票" for event in detail["history"]))
        self.api("get", f"settlement/requests/{row.pk}", user="handler")

    def test_provide_invoice_evidence_can_top_up_existing_usage_without_replacing_it(self):
        from ..settlement.models import PaymentRequestLine
        request = PaymentRequest.objects.create(ledger=self.ledger, number="TOPUP", kind="goods",
            purchase_order=self.order, supplier_name="测试供应商", payee_name="测试供应商", bank_account="62220000",
            amount=500,flow_version=3, status="running", scenario="payable", requested_date=timezone.localdate(),
            expected_payment_date=timezone.localdate(), payment_method="银行转账", requester_user_id="buyer", created_by_user_id="buyer")
        line = PaymentRequestLine.objects.create(ledger=self.ledger, request=request, line_no=1,
            purchase_order=self.order, amount=500, created_by_user_id="buyer")
        invoice = InputInvoice.objects.create(ledger=self.ledger, invoice_number="TOPUP-INVOICE", issuer_name="测试供应商",
            invoice_date=timezone.localdate(), invoice_type="增值税专用发票", purpose="goods", total_amount=500,
            status="verified", created_by_user_id="buyer")
        from ..attachments.models import Attachment, AttachmentLink
        original=Attachment.objects.create(ledger=self.ledger,storage_key="test/topup.pdf",filename="topup.pdf",size=1,sha256="c"*64,created_by_user_id="buyer")
        AttachmentLink.objects.create(ledger=self.ledger,attachment=original,object_type="invoice",object_id=invoice.pk,created_by_user_id="buyer")
        allocation = InvoiceAllocation.objects.create(ledger=self.ledger, invoice=invoice, purchase_order=self.order,
            amount=500, matched_by_user_id="buyer", created_by_user_id="buyer")
        usage = PaymentInvoiceUsage.objects.create(ledger=self.ledger, request=request, request_line=line,
            invoice=invoice, invoice_allocation=allocation, amount=200, provided_by_user_id="buyer", created_by_user_id="buyer")
        body = {"operationId": str(uuid4()),"flowVersion":3, "expectedVersion":1, "invoiceUsages": [{
            "invoiceAllocationId": str(allocation.pk), "requestLineNo": 1, "amount": "301.00"}]}
        self.api("post", f"settlement/requests/{request.pk}/invoices", body, user="buyer", status=400)
        usage.refresh_from_db()
        self.assertEqual(usage.amount, Decimal("200.00"))
        body["operationId"] = str(uuid4())
        body["invoiceUsages"][0]["amount"] = "300.00"
        self.api("post", f"settlement/requests/{request.pk}/invoices", body, user="buyer")
        usage.refresh_from_db()
        self.assertEqual(usage.amount, Decimal("500.00"))
        self.assertEqual(request.invoice_usages.count(), 1)
        self.api("post", f"settlement/requests/{request.pk}/invoices", {
            **body, "operationId": str(uuid4())}, user="buyer", status=409)
