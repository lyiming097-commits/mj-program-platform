"""Acceptance cases taken from the final V2.3 settlement implementation."""
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

from django.utils import timezone

from .test_settlement import SettlementFixtureMixin
from django.test import TestCase
from ..attachments.models import Attachment, AttachmentLink
from ..purchases.models import PurchaseOrder
from ..settlement.models import (
    InputInvoice, InvoiceAllocation, PayableAdjustment, PaymentRequest,
    PaymentRequestLine, PurchaseExpense, SettlementPolicy,
)


class SettlementPrototypeTests(SettlementFixtureMixin, TestCase):
    def command(self, **values):
        return {"operationId": str(uuid4()), "flowVersion":3, **values}

    def invoice(self, number="PROTOTYPE-INV", amount="100.00", purpose="goods", target=None):
        target = target or {"purchaseOrderId": str(self.order.pk)}
        body = self.command(
            ledgerId=str(self.ledger.pk), invoiceNumber=number, issuerName="测试供应商",
            invoiceType="增值税专用发票", invoiceDate=timezone.localdate().isoformat(),
            purpose=purpose, totalAmount=amount, taxRate="13.00", **self.invoice_face(amount),
            allocations=[{**target, "amount": amount}],
        )
        created = self.api("post", "settlement/invoices", body, user="buyer", status=201)["item"]
        original = Attachment.objects.create(
            ledger=self.ledger, storage_key=f"test/{number}.pdf", filename=f"{number}.pdf",
            size=1, sha256="a" * 64, created_by_user_id="buyer",
        )
        AttachmentLink.objects.create(
            ledger=self.ledger, attachment=original, object_type="invoice",
            object_id=created["id"], created_by_user_id="buyer",
        )
        return created, body

    def expense(self, amount="100.00"):
        return self.api("post", "settlement/expenses", self.command(
            ledgerId=str(self.ledger.pk), category="运输费用", issuerName="测试供应商",
            payeeName="垫付人员",registeredDate=timezone.localdate().isoformat(),ownerUserId="buyer",occurredDate=timezone.localdate().isoformat(),amount=amount,
            allocations=[{"purchaseOrderId": str(self.order.pk), "amount": amount}],
        ), user="buyer", status=201)["item"]

    def payment_request(self, amount="600.00", **extra):
        body=self.request_body(amount);body.update(extra)
        row=self.api('post','settlement/requests',body,user='buyer',status=201)['item']
        row=self.transition(row,'approve',user='supervisor')
        if row['invoiceRequiredLater']:row=self.transition(row,'confirm-invoice-later')
        return row

    def test_retention_without_release_date_is_held_but_does_not_reduce_partial_arrival_twice(self):
        self.order.header = {"qualifiedAmount": "250.00"}
        self.order.save(update_fields=["header"])
        SettlementPolicy.objects.create(
            ledger=self.ledger, purchase_order=self.order, retention_percent=10,
            created_by_user_id="finance",
        )
        row = self.api("get", f"settlement/purchases/{self.order.pk}", user="finance")["item"]["summary"]
        self.assertEqual(row["retention"], "100.00")
        self.assertEqual(Decimal(row["available"]), Decimal("250.00"))
        self.order.header = {"qualifiedAmount": "1000.00"}
        self.order.save(update_fields=["header"])
        row = self.api("get", f"settlement/purchases/{self.order.pk}", user="finance")["item"]["summary"]
        self.assertEqual(Decimal(row["available"]), Decimal("900.00"))

    def test_retention_release_and_partial_arrival_discount_use_final_prototype_formula(self):
        policy = SettlementPolicy.objects.create(
            ledger=self.ledger, purchase_order=self.order, retention_percent=10,
            retention_release_date=timezone.localdate() + timedelta(days=1), created_by_user_id="finance",
        )
        self.order.header = {"qualifiedAmount": "400.00"}
        self.order.save(update_fields=["header"])
        PayableAdjustment.objects.create(
            ledger=self.ledger, purchase_order=self.order, kind="price_discount", amount=200,
            reference="DISCOUNT", reason="供应商确认折让", confirmed_by_user_id="finance", created_by_user_id="finance",
        )
        row = self.api("get", f"settlement/purchases/{self.order.pk}", user="finance")["item"]["summary"]
        self.assertEqual(Decimal(row["qualified"]), Decimal("320.00"))
        self.assertEqual(Decimal(row["available"]), Decimal("320.00"))
        policy.retention_release_date = timezone.localdate()
        policy.save(update_fields=["retention_release_date"])
        row = self.api("get", f"settlement/purchases/{self.order.pk}", user="finance")["item"]["summary"]
        self.assertEqual(row["retention"], "0.00")

    def test_replacing_invoice_allocations_can_reduce_an_unused_invoice_amount(self):
        invoice, body = self.invoice(amount="500.00")
        self.api("put", f"settlement/invoices/{invoice['id']}", {
            **body, **self.command(), "expectedVersion": int(invoice["version"]),
            "totalAmount": "400.00", **self.invoice_face("400"), "allocations": [{"purchaseOrderId": str(self.order.pk), "amount": "400.00"}],
        }, user="buyer")
        self.assertEqual(InputInvoice.objects.get(pk=invoice["id"]).total_amount, Decimal("400.00"))

    def test_replacing_expense_allocations_can_reduce_an_unused_expense_amount(self):
        expense = self.expense()
        self.api("put", f"settlement/expenses/{expense['id']}", self.command(
            ledgerId=str(self.ledger.pk), expectedVersion=int(expense["version"]),
            category="运输费用", issuerName="测试供应商", payeeName="垫付人员", amount="80.00",
            registeredDate=timezone.localdate().isoformat(),ownerUserId="buyer",occurredDate=timezone.localdate().isoformat(),
            allocations=[{"purchaseOrderId": str(self.order.pk), "amount": "80.00"}],
        ), user="buyer")
        self.assertEqual(PurchaseExpense.objects.get(pk=expense["id"]).amount, Decimal("80.00"))

    def test_unused_verified_invoice_can_be_corrected_and_requires_review_again(self):
        invoice, body = self.invoice()
        self.api("post", f"settlement/invoices/{invoice['id']}/review",
                 self.command(result="verified",expectedVersion=InputInvoice.objects.get(pk=invoice["id"]).row_version), user="finance")
        row = InputInvoice.objects.get(pk=invoice["id"])
        self.api("put", f"settlement/invoices/{invoice['id']}", {
            **body, **self.command(), "expectedVersion": row.row_version, "note": "票面重新校对",
        }, user="buyer")
        row.refresh_from_db()
        self.assertEqual(row.status, "pending")
        self.assertEqual(row.reviews.count(), 1)
        self.assertTrue(AttachmentLink.objects.filter(object_type="invoice", object_id=row.pk).exists())

    def test_existing_expense_invoice_can_be_selected_and_unlinked_without_deleting_other_links(self):
        expense = self.expense()
        invoice, _ = self.invoice(purpose="mixed", target={"purchaseOrderId": str(self.order.pk)})
        InvoiceAllocation.objects.filter(invoice_id=invoice["id"]).update(amount=Decimal("60.00"))
        original_link = InvoiceAllocation.objects.get(invoice_id=invoice["id"], purchase_order=self.order)
        result = self.api("post", f"settlement/expenses/{expense['id']}/invoices", self.command(
            expectedVersion=int(expense["version"]), items=[{
                "invoiceId": invoice["id"], "expectedVersion": int(invoice["version"]), "amount": "40.00",
            }],
        ), user="buyer")["item"]
        self.assertEqual(InvoiceAllocation.objects.get(invoice_id=invoice["id"], expense_id=expense["id"]).amount, Decimal("40.00"))
        self.assertEqual(InvoiceAllocation.objects.get(invoice_id=invoice["id"], purchase_order=self.order).amount, Decimal("60.00"))
        self.assertTrue(InvoiceAllocation.objects.filter(pk=original_link.pk).exists())
        self.api("post", f"settlement/expenses/{expense['id']}/invoices", self.command(
            expectedVersion=int(result["version"]), items=[{"invoiceId": invoice["id"],
                "expectedVersion": InputInvoice.objects.get(pk=invoice["id"]).row_version, "amount": "0.00"}],
        ), user="buyer")
        self.assertFalse(InvoiceAllocation.objects.filter(invoice_id=invoice["id"], expense_id=expense["id"]).exists())
        self.assertEqual(InvoiceAllocation.objects.get(invoice_id=invoice["id"], purchase_order=self.order).amount, Decimal("60.00"))

    def test_accept_rechecks_arrival_after_request_was_submitted(self):
        request = self.payment_request()
        self.order.header = {"qualifiedAmount": "100.00"}
        self.order.save(update_fields=["header"])
        self.api("post", f"settlement/requests/{request['id']}/transition",
                 self.command(action="accept",expectedVersion=PaymentRequest.objects.get(pk=request["id"]).row_version), user="finance", status=400)
        self.assertEqual(PaymentRequest.objects.get(pk=request["id"]).status, "pool")

    def test_payment_rechecks_payable_after_finance_adjustment(self):
        request = self.payment_request()
        self.api("post", f"settlement/requests/{request['id']}/transition",
                 self.command(action="accept",expectedVersion=PaymentRequest.objects.get(pk=request["id"]).row_version), user="finance")
        PayableAdjustment.objects.create(
            ledger=self.ledger, purchase_order=self.order, kind="price_discount", amount=500,
            reference="AFTER-ACCEPT", reason="受理后调整", confirmed_by_user_id="finance", created_by_user_id="finance",
        )
        self.api("post", f"settlement/requests/{request['id']}/transactions", self.command(
            amount="600.00", paymentDate=timezone.localdate().isoformat(),
            paymentMethod="银行转账", bankVoucher="BLOCK-EXCESS",expectedVersion=PaymentRequest.objects.get(pk=request["id"]).row_version,feedbackSource="隔离反馈",payerAccountId=str(self.bank.pk),cashAccountId=str(self.cash.pk),
        ), user="finance", status=400)
        self.assertFalse(PaymentRequest.objects.get(pk=request["id"]).transactions.exists())

    def test_duplicate_deduction_reference_is_rejected(self):
        body = self.command(purchaseOrderId=str(self.order.pk), expectedVersion=self.order.row_version, kind="price_discount", amount="100.00",
                            reference="DISCOUNT-ONCE", reason="不能重复扣减")
        self.api("post", "settlement/adjustments", body, user="finance", status=201)
        self.order.refresh_from_db()
        self.api("post", "settlement/adjustments", {**body, **self.command(), 'expectedVersion':self.order.row_version}, user="finance", status=409)

    def test_refund_receipt_reduces_balance_and_duplicate_bank_reference_is_rejected(self):
        request = self.payment_request()
        self.api("post", f"settlement/requests/{request['id']}/transition", self.command(action="accept",expectedVersion=PaymentRequest.objects.get(pk=request["id"]).row_version), user="finance")
        self.api("post", f"settlement/requests/{request['id']}/transactions", self.command(
            amount="600.00", paymentDate=timezone.localdate().isoformat(),
            paymentMethod="银行转账", bankVoucher="REFUND-ORIGINAL-PAYMENT",expectedVersion=PaymentRequest.objects.get(pk=request["id"]).row_version,feedbackSource="隔离反馈",payerAccountId=str(self.bank.pk),cashAccountId=str(self.cash.pk),
        ), user="finance", status=201)
        self.api("post", "settlement/adjustments", self.command(
            purchaseOrderId=str(self.order.pk), expectedVersion=PurchaseOrder.objects.get(pk=self.order.pk).row_version, kind="price_discount", amount="500.00",
            reference="REFUND-DISCOUNT", reason="已付后确认折让",
        ), user="finance", status=201)
        body = self.command(purchaseOrderId=str(self.order.pk), expectedVersion=PurchaseOrder.objects.get(pk=self.order.pk).row_version, amount="40.00",
                            receivedDate=timezone.localdate().isoformat(), bankReference="REFUND-BANK-ONCE")
        self.api("post", "settlement/refunds", body, user="finance", status=201)
        self.api("post", "settlement/refunds", {**body, **self.command(), 'expectedVersion':PurchaseOrder.objects.get(pk=self.order.pk).row_version, "amount": "10.00"}, user="finance", status=409)
        row = self.api("get", f"settlement/purchases/{self.order.pk}", user="buyer")["item"]["summary"]
        self.assertEqual(Decimal(row["refund"]), Decimal("60.00"))
        self.assertEqual(Decimal(row["refundReceived"]), Decimal("40.00"))

    def test_multiple_existing_invoices_can_be_associated_in_one_command(self):
        expense = self.expense()
        items = []
        for number in ["ASSOC-MULTI-1", "ASSOC-MULTI-2"]:
            invoice = self.api("post", "settlement/invoices", self.command(
                ledgerId=str(self.ledger.pk), invoiceNumber=number, issuerName="测试供应商",
                invoiceType="增值税专用发票", invoiceDate=timezone.localdate().isoformat(),
                purpose="expense", totalAmount="50.00",
            ), user="buyer", status=201)["item"]
            items.append({"invoiceId": invoice["id"], "expectedVersion": int(invoice["version"]), "amount": "50.00"})
        self.api("post", f"settlement/expenses/{expense['id']}/invoices", self.command(
            expectedVersion=int(expense["version"]), items=items,
        ), user="buyer")
        self.assertEqual(InvoiceAllocation.objects.filter(expense_id=expense["id"]).count(), 2)

    def test_contract_policy_requires_due_date_and_reason(self):
        self.api("put", f"settlement/purchases/{self.order.pk}/policy", self.command(
            purchaseOrderId=str(self.order.pk), expectedVersion=1, maturityBasis="contract", note="有合同无日期",
        ), user="buyer", status=400)
        self.api("put", f"settlement/purchases/{self.order.pk}/policy", self.command(
            purchaseOrderId=str(self.order.pk), expectedVersion=1, note="",
        ), user="buyer", status=400)

    def test_purchaser_can_maintain_accepted_and_contract_policies(self):
        body = self.command(purchaseOrderId=str(self.order.pk), expectedVersion=1, maturityBasis="accepted",
                            prepayPercent="10.00", retentionPercent="5.00", note="供应商确认的普通结算约定")
        policy = self.api("put", f"settlement/purchases/{self.order.pk}/policy", body, user="buyer")["item"]
        self.assertEqual(policy["maturityBasis"], "accepted")
        contract = {**body, **self.command(), "expectedVersion": int(policy["version"]),
                    "maturityBasis": "contract", "contractDueDate": timezone.localdate().isoformat()}
        self.api("put", f"settlement/purchases/{self.order.pk}/policy", contract, user="outsider", status=403)
        self.api("put", f"settlement/purchases/{self.order.pk}/policy", {**body, **self.command()}, user="outsider", status=403)
        self.api("put", f"settlement/purchases/{self.order.pk}/policy", {**contract, **self.command()}, user="buyer")
        self.assertEqual(SettlementPolicy.objects.get(purchase_order=self.order).maturity_basis, "contract")

    def test_purchase_preview_exposes_real_material_lines_with_existing_object_scope(self):
        from ..purchases.models import PurchaseOrderLine
        line = PurchaseOrderLine.objects.create(
            ledger=self.ledger, order=self.order, line_no=1, item=self.item, item_code=self.item.code,
            item_name=self.item.name, model="验收规格", quantity=2, unit="件", unit_price=10,
            line_amount=20, created_by_user_id="buyer",
        )
        result = self.api("get", f"settlement/purchases/{self.order.pk}", user="buyer")["item"]
        self.assertEqual(result["lines"][0]["id"], str(line.pk))
        self.assertEqual(result["lines"][0]["model"], "验收规格")
        self.assertEqual(Decimal(result["lines"][0]["unitPrice"]), Decimal("10.00"))
        self.api("get", f"settlement/purchases/{self.order.pk}", user="handler")

    def test_expense_invoice_associations_roll_back_as_a_unit_and_reject_stale_invoice(self):
        expense = self.expense("100.00")
        invoices = []
        for number, amount in [("ASSOC-VALID", "60.00"), ("ASSOC-INVALID", "10.00")]:
            invoices.append(self.api("post", "settlement/invoices", self.command(
                ledgerId=str(self.ledger.pk), invoiceNumber=number, issuerName="测试供应商",
                invoiceType="增值税专用发票", invoiceDate=timezone.localdate().isoformat(),
                purpose="expense", totalAmount=amount,
            ), user="buyer", status=201)["item"])
        items = [{"invoiceId": row["id"], "expectedVersion": int(row["version"]), "amount": "40.00"} for row in invoices]
        self.api("post", f"settlement/expenses/{expense['id']}/invoices", self.command(
            expectedVersion=int(expense["version"]), items=items,
        ), user="buyer", status=400)
        self.assertFalse(InvoiceAllocation.objects.filter(expense_id=expense["id"]).exists())
        items[0]["expectedVersion"] = 999
        self.api("post", f"settlement/expenses/{expense['id']}/invoices", self.command(
            expectedVersion=int(expense["version"]), items=items[:1],
        ), user="buyer", status=409)
        self.assertFalse(InvoiceAllocation.objects.filter(expense_id=expense["id"]).exists())

    def test_expense_note_can_be_corrected_after_request_without_replacing_allocations(self):
        expense = self.expense()
        row = PurchaseExpense.objects.get(pk=expense["id"])
        allocation = row.allocations.get()
        PaymentRequest.objects.create(
            ledger=self.ledger, number="LOCKED-EXPENSE", kind="expense", expense=row,
            supplier_name="测试供应商", payee_name="垫付人员", bank_account="62220000", amount=100,
            status="pool", scenario="payable", requested_date=timezone.localdate(),
            expected_payment_date=timezone.localdate(), payment_method="银行转账",
            requester_user_id="buyer", created_by_user_id="buyer",
        )
        body = self.command(
            ledgerId=str(self.ledger.pk), expectedVersion=int(expense["version"]), category="运输费用",
            issuerName="测试供应商", payeeName="垫付人员", registeredDate=timezone.localdate().isoformat(),
            amount="100.00",ownerUserId="buyer",occurredDate=timezone.localdate().isoformat(), note="付款后补充说明", allocations=[{"purchaseOrderId": str(self.order.pk), "amount": "100.00"}],
        )
        self.api("put", f"settlement/expenses/{row.pk}", body, user="buyer")
        self.assertTrue(row.allocations.filter(pk=allocation.pk).exists())
        body.update(self.command(), expectedVersion=PurchaseExpense.objects.get(pk=row.pk).row_version, amount="90.00")
        body["allocations"][0]["amount"] = "90.00"
        self.api("put", f"settlement/expenses/{row.pk}", body, user="buyer", status=400)

    def test_finance_can_return_verified_invoice_and_it_reappears_in_overdue_invoice_queue(self):
        invoice, _ = self.invoice()
        self.api("post", f"settlement/invoices/{invoice['id']}/review", self.command(result="verified",expectedVersion=InputInvoice.objects.get(pk=invoice["id"]).row_version), user="finance")
        from ..settlement.models import PaymentInvoiceUsage
        request = PaymentRequest.objects.create(
            ledger=self.ledger, number="LATE-INVOICE", kind="goods", purchase_order=self.order,
            supplier_name="测试供应商", payee_name="测试供应商", bank_account="62220000", amount=100,
            status="running", scenario="payable", requested_date=timezone.localdate(),
            expected_payment_date=timezone.localdate(), payment_method="银行转账", invoice_due_date=timezone.localdate()-timedelta(days=1),
            requester_user_id="buyer", created_by_user_id="buyer",
        )
        line = PaymentRequestLine.objects.create(ledger=self.ledger, request=request, line_no=1,
            purchase_order=self.order, amount=100, created_by_user_id="buyer")
        PaymentInvoiceUsage.objects.create(ledger=self.ledger, request=request, request_line=line,
            invoice_id=invoice["id"], invoice_allocation=InvoiceAllocation.objects.get(invoice_id=invoice["id"]),
            amount=100, provided_by_user_id="buyer", created_by_user_id="buyer")
        self.api("post", f"settlement/invoices/{invoice['id']}/review", self.command(result="rejected",reason="核对后退回",expectedVersion=InputInvoice.objects.get(pk=invoice["id"]).row_version), user="finance")
        self.assertEqual(self.api("get", "settlement/requests?queue=invoice", user="finance")["total"], 1)
        self.api("post", f"settlement/requests/{request.pk}/transactions", self.command(
            amount="100.00", paymentDate=timezone.localdate().isoformat(), paymentMethod="银行转账", bankVoucher="REJECTED-INVOICE",
        ), user="finance", status=400)

    def test_due_queues_use_today_through_three_days_and_prior_dates_are_overdue(self):
        for offset in [-1, 0, 3, 4]:
            PaymentRequest.objects.create(
                ledger=self.ledger, number=f"DUE-{offset}", kind="non_order", supplier_name="独立收款方",
                payee_name="独立收款方", bank_account="62220000", amount=10, status="pool",
                requested_date=timezone.localdate(), expected_payment_date=timezone.localdate()+timedelta(days=offset),
                payment_method="银行转账", requester_user_id="buyer", created_by_user_id="buyer",
            )
        due = self.api("get", "settlement/requests?queue=due", user="finance")["items"]
        self.assertEqual({row["number"] for row in due}, {"DUE-0", "DUE-3"})
        overdue = self.api("get", "settlement/requests?queue=overdue", user="finance")["items"]
        self.assertEqual({row["number"] for row in overdue}, {"DUE--1"})
