"""Save a document and its editable allocations in the same settlement transaction."""
from decimal import Decimal

from ..audit.services import log
from ..shared.errors import require
from ..shared.services import check_version
from ..tasks.mutation_guards import require_mutable
from .models import InputInvoice, PurchaseExpense
from .document_edits import allocation_signature
from .services import (allocate_expense, allocate_invoice, create_expense, create_invoice,
                       update_expense, update_invoice, _validate_invoice_usages)


def save_invoice(ctx, data, invoice=None):
    from .v3_invoices import save_face, reconcile
    result = update_invoice(ctx, invoice, data) if invoice else create_invoice(ctx, data)
    row = InputInvoice.objects.get(pk=result["id"])
    save_face(ctx, row, data)
    from .v3_jobs import link_staged_originals
    link_staged_originals(ctx, row, data.get('stagedJobIds', []))
    if "allocations" in data:
        reconcile(ctx, row, data["allocations"])
    return {**result, "version": str(row.row_version)}


def save_expense(ctx, data, expense=None):
    from .expense_workspace import save_links, validate_cost_edit
    if expense:
        validate_cost_edit(expense, data)
    result = update_expense(ctx, expense, data) if expense else create_expense(ctx, data)
    row = PurchaseExpense.objects.get(pk=result["id"])
    from .v3_expenses import save_metadata
    save_metadata(ctx, row, data)
    if 'businessLinks' in data:
        save_links(ctx, row, data['businessLinks'], data.get('beneficiaryBases', []))
    if "allocations" in data and allocation_signature(data["allocations"], input=True) != allocation_signature(row.allocations.all()):
        row.allocations.all().delete()
        if data["allocations"]:
            allocate_expense(ctx, {"expenseId": row.pk, "expectedVersion": row.row_version, "items": data["allocations"]})
        row.refresh_from_db()
    return {**result, "version": str(row.row_version)}


def provide_invoices(ctx, row, data):
    ctx.require_business()
    require_mutable(request=row)
    check_version(row, data["expectedVersion"])
    require(row.flow_version == 3, "请核对结算流程版本")
    require(row.status not in {"withdrawn", "returned", "cancelled"}, "退回或撤回申请请修改重提")
    existing = sum((usage.amount for usage in row.invoice_usages.all()), Decimal("0.000000"))
    require(existing < row.amount, "该申请已有足额发票证据，请从详情核对", code="INVOICE_EVIDENCE_EXISTS")
    _validate_invoice_usages(ctx, data, row, list(row.lines.all()), append=True)
    for line in row.lines.all():
        total = sum((usage.amount for usage in line.invoice_usages.all()), Decimal("0.000000"))
        require(total <= line.amount, "补票金额不能超过申请行")
    row.row_version += 1
    row.updated_by_user_id = ctx.user_id
    row.save(update_fields=["row_version", "updated_by_user_id", "updated_at"])
    log(ctx, row, "provide_payment_invoices", {"count": len(data["invoiceUsages"])})
    return {"id": str(row.pk), "version": str(row.row_version)}
