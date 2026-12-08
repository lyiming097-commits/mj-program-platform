"""Task-detail settlement commands sharing the ledger transaction and idempotency lock."""
from ..audit.services import log
from ..shared.errors import require
from ..shared.serializers import record
from ..shared.services import check_version
from .models import PayableAdjustment
from ..tasks.mutation_guards import require_mutable
from .services import create_request, ensure_finance, order_for


def create_request_batch(ctx, data):
    require(bool(data["requests"]), "请选择付款内容")
    results = []
    for item in data["requests"]:
        require(str(item["ledgerId"]) == str(data["ledgerId"]), "付款申请不能跨账套", code="CROSS_LEDGER")
        require(item["kind"] in {"goods", "expense"}, "联合申请仅支持货款与辅费")
        results.append(create_request(ctx, item))
    return {"requests": results}


def record_red_invoice(ctx, pk, data):
    ensure_finance(ctx)
    row = PayableAdjustment.objects.select_for_update().get(pk=pk)
    order = order_for(ctx, row.purchase_order_id)
    require_mutable(order=order)
    check_version(row, data["expectedVersion"])
    require(row.kind != "agreement_credit", "货款抵扣无需红字凭据")
    before = row.red_invoice_reference
    row.red_invoice_reference = data["reference"]
    row.red_invoice_recorded_by_user_id = ctx.user_id
    row.row_version += 1
    row.updated_by_user_id = ctx.user_id
    row.save(update_fields=["red_invoice_reference", "red_invoice_recorded_by_user_id", "row_version", "updated_by_user_id", "updated_at"])
    log(ctx, row, "record_red_invoice", {"before": before, "reference": row.red_invoice_reference})
    return record(row)
