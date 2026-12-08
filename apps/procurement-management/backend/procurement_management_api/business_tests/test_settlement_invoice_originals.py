"""Supplement payment invoice originals without changing the underlying evidence."""
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import resolve
from django.utils import timezone

from .base import PREFIX
from .test_settlement import SettlementFixtureMixin
from django.test import TestCase
from ..attachments.models import Attachment, AttachmentLink
from ..settlement.models import InputInvoice, InvoiceAllocation, PaymentRequest


class SettlementInvoiceOriginalTests(SettlementFixtureMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.media = TemporaryDirectory()
        self.addCleanup(self.media.cleanup)
        config = override_settings(MEDIA_ROOT=self.media.name)
        config.enable()
        self.addCleanup(config.disable)

    def upload(self, invoice, *, user="buyer", version=None, name="原件.pdf", status=201):
        request = self.factory.post(PREFIX + "attachments", {
            "operationId":str(uuid4()), "objectType": "invoice", "objectId": str(invoice.pk),
            "expectedVersion": invoice.row_version if version is None else version,
            "file": SimpleUploadedFile(name, b"%PDF-1.4 invoice original "+name.encode(), "application/pdf"),
        }, format="multipart")
        request.auth_user_id = user
        response = resolve(request.path).func(request)
        self.assertEqual(response.status_code, status, response.data)
        return response.data

    def prepare_invoice(self):
        body = {
            "operationId": str(uuid4()), "ledgerId": str(self.ledger.pk),
            "invoiceNumber": "SUPPLEMENT-ORIGINAL", "issuerName": "测试供应商",
            "invoiceType": "增值税专用发票", "invoiceDate": timezone.localdate().isoformat(),
            "purpose": "goods", "totalAmount": "100.00", "taxRate": "13.00", **self.invoice_face(),
            "allocations": [{"purchaseOrderId": str(self.order.pk), "amount": "100.00"}],
        }
        created = self.api("post", "settlement/invoices", body, user="buyer", status=201)["item"]
        invoice = InputInvoice.objects.get(pk=created["id"])
        self.upload(invoice)
        invoice.refresh_from_db()
        self.api("post", f"settlement/invoices/{invoice.pk}/review", {
            "operationId": str(uuid4()), "expectedVersion": invoice.row_version, "result": "verified",
        }, user="finance")
        allocation = invoice.allocations.get()
        request = self.api("post", "settlement/requests", {
            "operationId": str(uuid4()), "ledgerId": str(self.ledger.pk),
            "flowVersion":3,"accountingSubject":"2202","supervisorUserId":"supervisor",
            "kind": "goods", "scenario": "payable", "purchaseOrderId": str(self.order.pk),
            "supplierName": "测试供应商", "payeeName": "测试供应商", "bankAccount": "62220000",
            "amount": "100.00", "expectedPaymentDate": timezone.localdate().isoformat(),
            "paymentMethod": "银行转账", "note": "原件补充回归",
            "lines": [{"purchaseOrderId": str(self.order.pk), "expectedVersion":self.order.row_version,"amount": "100.00"}],
            "invoiceUsages": [{"invoiceAllocationId": str(allocation.pk), "requestLineNo": 1, "amount": "100.00"}],
        }, user="buyer", status=201)["item"]
        request=self.transition(request,"approve",user="supervisor")
        invoice.refresh_from_db()
        return invoice, request, body

    def test_used_invoice_accepts_additional_originals_and_requires_review_before_further_payment(self):
        invoice, request, _ = self.prepare_invoice()
        self.api("post", f"settlement/requests/{request['id']}/transition", {
            "operationId": str(uuid4()),"flowVersion":3,"expectedVersion":int(request["version"]), "action": "accept",
        }, user="finance")
        payment = {"amount": "40.00", "paymentDate": timezone.localdate().isoformat(),
                   "paymentMethod": "银行转账", "bankVoucher": "BEFORE-SUPPLEMENT"}
        self.api("post", f"settlement/requests/{request['id']}/transactions", {
            **self.payment_body(request), **payment,
        }, user="finance", status=201)
        original = AttachmentLink.objects.get(object_type="invoice", object_id=invoice.pk)
        original_bytes = (Path(self.media.name) / original.attachment.storage_key).read_bytes()
        allocation_id = invoice.allocations.get().pk
        usage_id = invoice.payment_usages.get().pk
        old_version = invoice.row_version
        self.upload(invoice, name="补充原件.pdf")
        invoice.refresh_from_db()
        self.upload(invoice, user="finance", name="财务补充原件.pdf",status=403)
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, "pending")
        self.assertEqual(invoice.row_version, old_version + 1)
        self.assertEqual(invoice.reviews.count(), 1)
        self.assertEqual(invoice.allocations.get().pk, allocation_id)
        self.assertEqual(invoice.payment_usages.get().pk, usage_id)
        self.assertEqual(invoice.total_amount, Decimal("100.00"))
        self.assertEqual(AttachmentLink.objects.filter(object_type="invoice", object_id=invoice.pk).count(), 2)
        self.assertEqual((Path(self.media.name) / original.attachment.storage_key).read_bytes(), original_bytes)
        self.assertEqual(PaymentRequest.objects.get(pk=request["id"]).transactions.get().amount, Decimal("40.00"))
        remaining = {**payment, "amount": "60.00", "bankVoucher": "AFTER-SUPPLEMENT"}
        self.api("post", f"settlement/requests/{request['id']}/transactions", {
            **self.payment_body(request), **remaining,
        }, user="finance", status=400)
        self.api("post", f"settlement/invoices/{invoice.pk}/review", {
            "operationId": str(uuid4()), "expectedVersion": invoice.row_version, "result": "verified",
        }, user="finance")
        self.api("post", f"settlement/requests/{request['id']}/transactions", {
            **self.payment_body(request), **remaining,
        }, user="finance", status=201)
        self.assertEqual(invoice.reviews.count(), 2)
        detail = self.api("get", f"settlement/requests/{request['id']}", user="finance")["item"]
        self.assertEqual(detail["paid"], "100.000000")

    def test_supplement_does_not_unlock_face_allocations_or_void(self):
        invoice, _, body = self.prepare_invoice()
        allocation_id = invoice.allocations.get().pk
        self.upload(invoice, name="补充原件.pdf")
        invoice.refresh_from_db()
        self.api("put", f"settlement/invoices/{invoice.pk}", {
            **body, "operationId": str(uuid4()), "expectedVersion": invoice.row_version,
            "totalAmount": "90.00", "allocations": [],
        }, user="buyer", status=400)
        blocked = self.api("post", f"settlement/invoices/{invoice.pk}/allocations", {
            "operationId": str(uuid4()), "expectedVersion": invoice.row_version,
            "purchaseOrderId": str(self.order.pk), "amount": "0.01",
        }, user="buyer", status=400)
        self.assertIn("超过票面金额", blocked["error"])
        self.api("post", f"settlement/invoices/{invoice.pk}/void", {
            "operationId": str(uuid4()), "expectedVersion": invoice.row_version, "reason": "不能作废已用证据",
        }, user="finance", status=400)
        invoice.refresh_from_db()
        self.assertEqual(invoice.total_amount, Decimal("100.00"))
        self.assertEqual(invoice.allocations.get().pk, allocation_id)
        self.assertEqual(InvoiceAllocation.objects.get(pk=allocation_id).amount, Decimal("100.00"))

    def test_stale_unauthorized_and_void_uploads_leave_no_file_or_record(self):
        invoice, _, _ = self.prepare_invoice()
        self.upload(invoice, version=invoice.row_version - 1, status=409)
        self.upload(invoice, user="outsider", status=403)
        invoice.status = "void"
        invoice.save(update_fields=["status"])
        self.upload(invoice, status=400)
        self.assertEqual(Attachment.objects.count(), 1)
        self.assertEqual(len(list(Path(self.media.name).glob("*/content"))), 1)

    def test_failed_supplement_rolls_back_file_status_and_version(self):
        invoice, _, _ = self.prepare_invoice()
        previous_version = invoice.row_version
        with patch("procurement_management_api.attachments.services.log", side_effect=RuntimeError("audit unavailable")):
            with self.assertRaisesRegex(RuntimeError, "audit unavailable"):
                self.upload(invoice, name="失败的补充原件.pdf")
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, "verified")
        self.assertEqual(invoice.row_version, previous_version)
        self.assertEqual(invoice.reviews.count(), 1)
        self.assertEqual(Attachment.objects.count(), 1)
        self.assertEqual(len(list(Path(self.media.name).glob("*/content"))), 1)
