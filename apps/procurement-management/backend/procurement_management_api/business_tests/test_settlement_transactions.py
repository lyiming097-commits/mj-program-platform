"""Exercise real PostgreSQL autocommit and concurrent settlement commands."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from uuid import uuid4

from django.db import close_old_connections, connection, connections
from django.test import TransactionTestCase
from django.urls import resolve
from django.utils import timezone
from rest_framework.test import APIRequestFactory

from .base import PREFIX
from .test_settlement import SettlementFixtureMixin
from ..settlement.models import InvoiceAllocation, PurchaseExpense


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL row locks")
class SettlementTransactionTests(SettlementFixtureMixin, TransactionTestCase):
    def command(self, **values):
        return {"operationId": str(uuid4()), "flowVersion":3, **values}

    def test_autocommit_draft_submit_accept_payment_and_correction(self):
        body = self.command(
            ledgerId=str(self.ledger.pk),kind="non_order",supervisorUserId="supervisor",accountingSubject="2241",
            invoiceRequiredLater=True,invoiceLaterReason="隔离验收",invoiceOwnerUserId="buyer",invoiceDueDate=self.due, supplierName="外部服务商", payeeName="外部服务商",
            bankAccount="62220000", amount="10.00", expectedPaymentDate=timezone.localdate().isoformat(),
            paymentMethod="银行转账", note="真实事务验收", lines=[{"subject": "独立服务", "amount": "10.00"}],
        )
        draft = self.api("post", "settlement/drafts", body, status=201)["item"]
        updated = self.api("put", f"settlement/drafts/{draft['id']}", {
            **body, **self.command(), "expectedVersion": int(draft["version"]), "note": "更正说明",
        })["item"]
        self.api("post", f"settlement/drafts/{draft['id']}/action", self.command(
            expectedVersion=int(updated["version"]), action="submit",
        ))
        request = self.api("get", "settlement/requests?queue=all")["items"][0]
        request=self.accepted(request)
        payment = self.api("post", f"settlement/requests/{request['id']}/transactions", self.command(
            amount="5.00", paymentDate=timezone.localdate().isoformat(), paymentMethod="银行转账",
            bankVoucher="AUTOCOMMIT-PAY",expectedVersion=int(request["version"]),feedbackSource="隔离回执",payerAccountId=str(self.bank.pk),cashAccountId=str(self.cash.pk),
        ), user="finance", status=201)["item"]
        self.api("post", f"settlement/transactions/{payment['id']}/correct", self.command(
            expectedVersion=int(payment["version"]), replacesTransactionId=payment["id"],
            amount="4.00", paymentDate=timezone.localdate().isoformat(), paymentMethod="银行转账",
            bankVoucher="AUTOCOMMIT-CORRECT", correctionReason="更正实际金额",feedbackSource="隔离更正",payerAccountId=str(self.bank.pk),cashAccountId=str(self.cash.pk),
        ), user="finance", status=201)
        result = self.api("get", f"settlement/requests/{request['id']}")["item"]
        self.assertEqual(result["paid"], "4.000000")
        self.assertEqual(len(result["transactions"]), 2)

    def associations(self):
        expense = self.api("post", "settlement/expenses", self.command(
            ledgerId=str(self.ledger.pk), category="运输费用", issuerName="测试供应商", payeeName="测试供应商",
            registeredDate=timezone.localdate().isoformat(),occurredDate=timezone.localdate().isoformat(),ownerUserId="buyer", amount="100.00",
        ), status=201)["item"]
        invoice = self.api("post", "settlement/invoices", self.command(
            ledgerId=str(self.ledger.pk), invoiceNumber="CONCURRENT-INVOICE", issuerName="测试供应商",
            invoiceType="增值税专用发票", invoiceDate=timezone.localdate().isoformat(),
            purpose="expense", totalAmount="100.00",taxRate="0",**self.invoice_face(),
        ), status=201)["item"]
        return expense, self.command(expectedVersion=int(expense["version"]), items=[{
            "invoiceId": invoice["id"], "expectedVersion": int(invoice["version"]), "amount": "100.00",
        }])

    def race(self, path, bodies):
        start = Barrier(2)

        def worker(body):
            close_old_connections()
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SET lock_timeout = '10s'")
                request = APIRequestFactory().post(PREFIX + path, body, format="json")
                request.auth_user_id = request.auth_user_name = request.auth_actor_user_id = ("finance" if path.endswith("/review") else "manager")
                request.auth_is_proxy = request.auth_can_use_system_admin = False
                start.wait(timeout=10)
                match = resolve(request.path)
                response = match.func(request, **match.kwargs)
                return response.status_code, response.data
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(worker, body) for body in bodies]
            return [future.result(timeout=20) for future in futures]

    def test_concurrent_association_rejects_stale_version_without_duplicate_allocations(self):
        expense, body = self.associations()
        results = self.race(f"settlement/expenses/{expense['id']}/invoices", [body, {**body, **self.command()}])
        self.assertEqual(sorted(status for status, _ in results), [200, 409], results)
        self.assertEqual(InvoiceAllocation.objects.filter(expense_id=expense["id"]).count(), 1)
        self.assertEqual(PurchaseExpense.objects.get(pk=expense["id"]).row_version, int(expense["version"]) + 1)

    def test_concurrent_same_operation_replays_one_result(self):
        expense, body = self.associations()
        results = self.race(f"settlement/expenses/{expense['id']}/invoices", [body, body])
        self.assertEqual([status for status, _ in results], [200, 200], results)
        self.assertEqual(results[0][1], results[1][1])
        self.assertEqual(InvoiceAllocation.objects.filter(expense_id=expense["id"]).count(), 1)

    def test_concurrent_invoice_review_uses_current_version_after_ledger_lock(self):
        from ..attachments.models import Attachment, AttachmentLink
        from ..settlement.models import InputInvoice
        expense, body = self.associations()
        self.api("post", f"settlement/expenses/{expense['id']}/invoices", body)
        invoice = InputInvoice.objects.get(pk=body["items"][0]["invoiceId"])
        attachment = Attachment.objects.create(
            ledger=self.ledger, storage_key="test/concurrent-invoice.pdf", filename="invoice.pdf",
            size=1, sha256="a" * 64, created_by_user_id="manager",
        )
        AttachmentLink.objects.create(ledger=self.ledger, attachment=attachment, object_type="invoice",
                                      object_id=invoice.pk, created_by_user_id="manager")
        review = self.command(expectedVersion=invoice.row_version, result="verified")
        results = self.race(f"settlement/invoices/{invoice.pk}/review", [review, {**review, **self.command()}])
        self.assertEqual(sorted(status for status, _ in results), [200, 409], results)
        self.assertEqual(invoice.reviews.count(), 1)
