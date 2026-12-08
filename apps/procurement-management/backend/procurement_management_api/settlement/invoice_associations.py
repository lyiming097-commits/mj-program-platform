"""Edit an expense's associations to existing invoices as one command."""
from decimal import Decimal

from ..audit.services import log
from ..shared.errors import require
from ..shared.serializers import record
from ..shared.services import check_version
from ..tasks.mutation_guards import require_mutable
from .models import InputInvoice


def associate_expense_invoices(ctx, expense, data):
    from .services import allocate_invoice, ensure_write, money, update_invoice

    ensure_write(ctx)
    require_mutable(expense=expense)
    check_version(expense, data["expectedVersion"])
    require(expense.status == "registered", "费用已作废")
    requested = {str(item["invoiceId"]): item for item in data["items"]}
    require(len(requested) == len(data["items"]), "不能重复选择同一张发票")
    selected = {key: item for key, item in requested.items() if money(item["amount"]) > 0}
    require(sum((money(item["amount"]) for item in selected.values()), Decimal("0")) <= expense.amount,
            "关联发票金额合计超过辅费金额")
    current_ids = set(str(pk) for pk in expense.invoice_allocations.exclude(
        invoice__status="void").values_list("invoice_id", flat=True))
    require(current_ids.issubset(requested), "发票关联已变化，请重新加载后核对", code="VERSION_CONFLICT", status=409)
    invoices = list(InputInvoice.objects.select_for_update().filter(
        pk__in=current_ids | set(selected), ledger_id=expense.ledger_id).order_by("pk"))
    require(set(selected).issubset({str(row.pk) for row in invoices}),
            "发票不存在或不属于当前账套", code="NOT_FOUND", status=404)
    additions = []
    for invoice in invoices:
        chosen = selected.get(str(invoice.pk))
        if str(invoice.pk) in requested:
            check_version(invoice, requested[str(invoice.pk)]["expectedVersion"])
        if chosen:
            require(invoice.status != "void" and invoice.purpose in {"expense", "mixed"}
                    and invoice.issuer_name == expense.issuer_name,
                    "请选择当前账套、开票方一致的辅费发票")
        links = list(invoice.allocations.all())
        existing = [link for link in links if link.expense_id == expense.pk]
        target_amount = money(chosen["amount"]) if chosen else Decimal("0")
        if sum((link.amount for link in existing), Decimal("0")) == target_amount:
            continue
        updated = update_invoice(ctx, invoice, {**record(invoice), "invoiceDate": invoice.invoice_date,
                                               "expectedVersion": invoice.row_version})
        invoice.allocations.filter(expense=expense).delete()
        if chosen:
            additions.append({"invoiceId": invoice.pk, "expenseId": expense.pk, "amount": target_amount,
                              "expectedVersion": int(updated['version'])})
    for allocation in additions:
        allocate_invoice(ctx, allocation)
    expense.row_version += 1
    expense.updated_by_user_id = ctx.user_id
    expense.save(update_fields=["row_version", "updated_by_user_id", "updated_at"])
    log(ctx, expense, "associate_expense_invoices", {"count": len(selected)})
    return {"id": str(expense.pk), "version": str(expense.row_version)}
