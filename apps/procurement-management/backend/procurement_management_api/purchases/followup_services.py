from django.utils import timezone
from ..access.permissions import visible_purchases, require_purchase_writer
from ..shared.services import get_locked, touch, find
from ..shared.errors import require
from ..audit.services import log
from .models import PurchaseOrderLine, ArrivalFollowup
from .queries import warehouse_fact
from .material_policy import policy_transaction
from ..catalogs.models import Ledger


@policy_transaction
def followup(ctx, pk, data):
    # Arrival forecasts participate in signed production issue confirmations.
    # Keep settings -> ledger -> purchase order, like issue and purchase writers.
    original = visible_purchases(ctx).filter(pk=pk).first()
    require(original is not None, '对象不存在或无权访问', code='NOT_FOUND', status=404)
    Ledger.objects.select_for_update().get(pk=original.ledger_id)
    order = get_locked(visible_purchases(ctx), pk, data["expectedVersion"])
    require_purchase_writer(ctx, order)
    require(order.status == "ordered", "仅已下单采购可以跟进到货")
    line = find(PurchaseOrderLine, data["orderLineId"], ledger_id=order.ledger_id)
    require(line.order_id == order.pk, "采购行不属于当前订单")
    due, expected = (
        line.required_date or order.required_date,
        data.get("expectedArrivalDate"),
    )
    fact = warehouse_fact(line)
    late = due and (
        (expected and expected > due)
        or (
            timezone.localdate() > due
            and (not fact or fact.qualified_quantity < line.quantity)
        )
    )
    require(not late or data["delayReason"], "发生延期必须填写延期原因")
    ArrivalFollowup.objects.create(
        ledger=order.ledger,
        order=order,
        order_line=line,
        expected_arrival_date=expected,
        next_followup_date=data.get("nextFollowupDate"),
        delay_reason=data["delayReason"],
        note=data["note"],
        created_by_user_id=ctx.user_id,
    )
    touch(order, ctx)
    log(ctx, order, "arrival_followup", {"lineId": str(line.pk)})
    return order
