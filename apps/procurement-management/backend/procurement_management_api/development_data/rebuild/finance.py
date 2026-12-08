"""Simulated, watermarked invoice evidence and real allocation/payment commands."""

from decimal import Decimal

import pymupdf
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from ...attachments.storage import store_file
from ...purchases.models import PurchaseOrder
from ...settlement import services
from ...settlement.allocation_services import allocate_expense
from ...settlement.models import InputInvoice, PaymentRequest, PurchaseExpense
from ...settlement.serializers import ExpenseInput, InvoiceInput
from ...settings.resolver import effective_data
from ...settings.policy import options_at
from ...tasks.flow_inputs import ExpenseConfirmationInput
from .common import DATASET, NOTE, identity
from .common import flow, validated


def option(ledger, path):
    data = effective_data(ledger.pk)
    data = options_at(data, path)
    return next(row["label"] for row in data if row.get("enabled", True))


def settle(task, catalog, ctxs, paths, *, progress=None):
    buyer, finance = ctxs["purchaser"], ctxs["finance"]
    profile, ledger, today = catalog["profile"], catalog["ledger"], timezone.localdate()
    supplier = profile.supplier
    result = services.create_expense(
        buyer,
        validated(
            ExpenseInput,
            {
                "operationId": str(identity("expense")),
                "ledgerId": str(ledger.pk),
                "category": option(ledger, "options.purchaseExpenseCategories"),
                "issuerName": supplier.name,
                "payeeName": supplier.name,
                "serviceSupplierId": str(supplier.pk),
                "payeeSupplierId": str(supplier.pk),
                "amount": "20.00",
                "registeredDate": today.isoformat(),
                "note": NOTE,
            },
        ),
    )
    expense = PurchaseExpense.objects.get(pk=result["id"])
    allocate_expense(
        buyer,
        {
            "expenseId": expense.pk,
            "taskId": task.pk,
            "amount": expense.amount,
            "expectedVersion": expense.row_version,
        },
    )
    orders = list(PurchaseOrder.objects.filter(allocations__task=task).distinct())
    entries = [
        ("purchaseOrderId", order, services.contract_total(order)) for order in orders
    ]
    entries.append(("expenseId", expense, expense.amount))
    total = sum((value for _, _, value in entries), Decimal(0))
    result = services.create_invoice(
        buyer,
        validated(
            InvoiceInput,
            {
                "operationId": str(identity("invoice")),
                "ledgerId": str(ledger.pk),
                "invoiceNumber": "DEV-SIMULATED-WH-V2-001",
                "issuerSupplierId": str(supplier.pk),
                "issuerName": supplier.name,
                "invoiceType": option(ledger, "options.invoiceTypes"),
                "invoiceDate": today.isoformat(),
                "purpose": "mixed",
                "totalAmount": str(total),
                "note": NOTE,
            },
        ),
    )
    invoice = InputInvoice.objects.get(pk=result["id"])
    # A real file keeps preview/download meaningful; the document is visibly fake.
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text((60, 100), "SIMULATED INVOICE - DEVELOPMENT ONLY", fontsize=18)
        page.insert_text(
            (60, 145), "NOT A TAX INVOICE. NOT VALID FOR PAYMENT.", fontsize=12
        )
        page.insert_text((60, 180), f"Dataset: {DATASET} / Total: {total}", fontsize=11)
        file = SimpleUploadedFile(
            "SIMULATED-invoice.pdf", pdf.tobytes(), content_type="application/pdf"
        )
    store_file(buyer, invoice, "invoice", file, paths, content_type="application/pdf")
    allocations = []
    for index, (field, target, amount) in enumerate(entries, 1):
        invoice.refresh_from_db()
        allocation = services.allocate_invoice(
            buyer,
            {
                "invoiceId": invoice.pk,
                field: target.pk,
                "amount": amount,
                "expectedVersion": invoice.row_version,
            },
        )
        allocations.append((field, target, amount, allocation["id"]))
        if progress and (index % 10 == 0 or index == len(entries)):
            progress(f"模拟发票分摊：{index}/{len(entries)}")
    invoice.refresh_from_db()
    services.review_invoice(
        finance, invoice, {"expectedVersion": invoice.row_version, "result": "verified"}
    )
    for index, (field, target, amount, allocation_id) in enumerate(allocations, 1):
        if field == "purchaseOrderId":
            # This fixture uses an explicit due-on-contract settlement policy;
            # never fill qualifiedAmount headers to impersonate warehouse facts.
            policy = services.policy_for(target, create=True)
            policy.maturity_basis, policy.contract_due_date, policy.note = (
                "contract",
                today,
                NOTE,
            )
            policy.save()
        result = services.create_request(
            buyer,
            {
                "ledgerId": ledger.pk,
                "kind": "goods" if field == "purchaseOrderId" else "expense",
                "scenario": "payable",
                field: target.pk,
                "supplierName": supplier.name,
                "payeeName": supplier.name,
                "bankAccount": "SIMULATED-NO-BANK-ACCOUNT",
                "amount": amount,
                "expectedPaymentDate": today,
                "paymentMethod": option(ledger, "options.paymentMethods"),
                "note": NOTE,
                "lines": [{field: str(target.pk), "amount": str(amount)}],
                "invoiceUsages": [
                    {
                        "invoiceAllocationId": allocation_id,
                        "requestLineNo": 1,
                        "amount": amount,
                    }
                ],
            },
        )
        request = PaymentRequest.objects.get(pk=result["id"])
        services.transition_request(
            finance,
            request,
            {"action": "accept", "expectedVersion": request.row_version},
        )
        request.refresh_from_db()
        services.register_transaction(
            finance,
            request,
            {
                "expectedVersion": request.row_version,
                "amount": amount,
                "paymentDate": today,
                "paymentMethod": option(ledger, "options.paymentMethods"),
                "bankVoucher": f"DEV-NOT-A-BANK-VOUCHER-{index:03d}",
                "note": NOTE,
            },
        )
        if progress and (index % 10 == 0 or index == len(allocations)):
            progress(f"模拟付款登记：{index}/{len(allocations)}")
    flow(buyer, task, "expense-confirmation", ExpenseConfirmationInput, confirmed=True)
