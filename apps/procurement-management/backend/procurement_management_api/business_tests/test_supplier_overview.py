from datetime import timedelta
from django.utils import timezone

from ..purchases.models import PurchaseContractVersion
from ..settlement.models import InputInvoice, InvoiceAllocation, PayableAdjustment, PaymentRequest, PaymentRequestLine, PaymentTransaction, PaymentTransactionLine
from ..supplier_relations.models import AgreementReceipt, SupplierAgreement
from ..warehouse.models import WarehouseFeedback
from .test_supplier_relations import SupplierRelationsApiTests


class SupplierOverviewTests(SupplierRelationsApiTests):
    def overview(self, query=""):
        return self.api("get", f"supplier-relations/{self.profile.supplier_id}/overview?ledgerId={self.ledger.pk}{query}")["item"]

    def test_receipts_use_current_versions_and_actual_returns(self):
        line = self.order.lines.get()
        common = dict(ledger=self.ledger, order_line=line, source_app="warehouse-management", external_id="receipt", received_quantity="10", inspected_quantity="10", qualified_quantity="8", abnormal_quantity="0", status="partial", as_of=timezone.now(), created_by_user_id="buyer")
        WarehouseFeedback.objects.create(**common, source_revision=1, is_current=False)
        WarehouseFeedback.objects.create(**common, source_revision=2, source_snapshot={"returnedPostedQuantity": "2", "returnedUnpostedQuantity": "0"})
        data = self.overview()
        finance = data["financialSummary"]
        self.assertEqual(finance["arrivalAmount"], "120.00")
        self.assertEqual(finance["returnAmount"], "24.00")
        self.assertEqual(finance["unreceivedAmount"], "24.00")
        self.assertTrue(finance["arrivalComplete"])

    def test_unknown_receipts_are_not_estimated_from_order_status(self):
        finance = self.overview()["financialSummary"]
        self.assertIsNone(finance["arrivalAmount"])
        self.assertIsNone(finance["returnAmount"])
        self.assertEqual(finance["missingReceiptLines"], 1)

    def test_settlement_fallback_and_mixed_terms_use_frozen_contract(self):
        contract = PurchaseContractVersion.objects.create(
            ledger=self.ledger, order=self.order, version_no=2,
            content_signature="supplier-settlement-frozen-v2",
            header_snapshot={"settlementTerms": "月结30天", "paymentMethod": "银行转账"},
            lines_snapshot=[], total_amount="120.00", created_by_user_id="buyer",
        )
        self.order.ordered_contract = contract
        self.order.generated_contract = contract
        self.order.header = {"settlementTerms": "不应覆盖历史快照"}
        self.order.save()
        effective = self.overview()["settlementDefault"]["effective"]
        self.assertEqual(effective["settlementTerms"], "月结30天")
        self.assertEqual(effective["sourceLabel"], "采购订单约定")

    def test_date_filter_does_not_recalculate_agreement_progress(self):
        today = timezone.localdate()
        agreement = SupplierAgreement.objects.create(ledger=self.ledger, supplier=self.profile.supplier, agreement_type="rebate", metric="amount", threshold_amount="150", return_amount="30", effective_from=today, effective_to=today + timedelta(days=1), owner_user_id="buyer", created_by_user_id="buyer")
        AgreementReceipt.objects.create(ledger=self.ledger, agreement=agreement, receipt_date=today, amount="30", quantity="0", created_by_user_id="buyer")
        data = self.overview(f"&startDate={today + timedelta(days=3)}&endDate={today + timedelta(days=4)}")
        self.assertEqual(data["statistics"]["orderCount"], 0)
        self.assertEqual(data["agreements"][0]["progressAmount"], "120.00")
        self.assertFalse(data["agreements"][0]["achieved"])
        self.assertEqual(data["agreements"][0]["remainingAmount"], "0")
        self.assertEqual(data["agreements"][0]["summaryStatus"], "completed")

    def test_finance_overview_uses_existing_settlement_read_scope(self):
        data = self.api("get", f"supplier-relations/{self.profile.supplier_id}/overview?ledgerId={self.ledger.pk}", user="finance")["item"]
        self.assertEqual(data["statistics"]["purchaseTotal"], "120.00")

    def test_mixed_payments_adjustments_void_invoices_and_fact_dates(self):
        from ..catalogs.models import Supplier, SupplierLedgerProfile
        from ..purchases.models import PurchaseOrder
        supplier = Supplier.objects.create(code="OTHER-SUP", name="另一供应商", created_by_user_id="buyer")
        profile = SupplierLedgerProfile.objects.create(ledger=self.ledger, supplier=supplier, created_by_user_id="buyer")
        other = PurchaseOrder.objects.create(ledger=self.ledger, number="PO-OTHER", supplier_profile=profile, status="ordered", created_by_user_id="buyer")
        today = timezone.localdate()
        request = PaymentRequest.objects.create(ledger=self.ledger, number="PR-MIXED", kind="goods", amount="100", supplier_name="混合", payee_name="混合", bank_account="test", requested_date=today-timedelta(days=90), expected_payment_date=today, payment_method="银行转账", requester_user_id="buyer", created_by_user_id="buyer")
        first = PaymentRequestLine.objects.create(ledger=self.ledger, request=request, line_no=1, purchase_order=self.order, amount="30", created_by_user_id="buyer")
        second = PaymentRequestLine.objects.create(ledger=self.ledger, request=request, line_no=2, purchase_order=other, amount="70", created_by_user_id="buyer")
        tx = PaymentTransaction.objects.create(ledger=self.ledger, request=request, number="PAY-MIXED", amount="100", payment_date=today, payment_method="银行转账", bank_voucher="V-MIXED", payee_name="混合", bank_account="test", registered_by_user_id="finance", created_by_user_id="finance")
        for line in (first, second):
            PaymentTransactionLine.objects.create(ledger=self.ledger, transaction=tx, request=request, request_line=line, amount=line.amount, created_by_user_id="finance")
        PayableAdjustment.objects.create(ledger=self.ledger, purchase_order=self.order, kind="credit", amount="10", reference="ADJ-1", reason="核对调整", confirmed_by_user_id="finance", created_by_user_id="finance")
        invoice = InputInvoice.objects.create(ledger=self.ledger, invoice_number="VOID-INVOICE", issuer_name=supplier.name, invoice_type="发票", invoice_date=today, purpose="goods", total_amount="20", status="void", created_by_user_id="finance")
        InvoiceAllocation.objects.create(ledger=self.ledger, invoice=invoice, purchase_order=self.order, amount="20", matched_by_user_id="finance", created_by_user_id="finance")
        data = self.overview()
        self.assertEqual(data["statistics"]["paidAmount"], "30.00")
        self.assertEqual(data["statistics"]["unpaidAmount"], "80.00")
        self.assertEqual(data["statistics"]["unbilledAmount"], "120.00")
        records = self.api("get", f"supplier-relations/{self.profile.supplier_id}/records?ledgerId={self.ledger.pk}&startDate={today}&endDate={today}")["item"]
        self.assertEqual(records["paymentRequests"], [])
        self.assertEqual(records["payments"][0]["amount"], "30.00")
