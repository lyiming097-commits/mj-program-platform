from django.db import transaction
from django.utils import timezone
from ..access.permissions import visible_purchases, require_purchase_writer
from ..shared.services import get_locked, find, touch, number, check_version
from ..shared.errors import require
from ..shared.serializers import record
from ..audit.services import log
from ..warehouse.models import WarehouseFeedback
from .models import PurchaseOrderLine, ReturnRequest, ReturnResolution
from .queries import return_available, warehouse_fact
from .material_policy import policy_transaction
from ..catalogs.models import Ledger


@policy_transaction
def request_return(ctx, pk, data):
    original = visible_purchases(ctx).filter(pk=pk).first()
    require(original is not None, '对象不存在或无权访问', code='NOT_FOUND', status=404)
    Ledger.objects.select_for_update().get(pk=original.ledger_id)
    order = get_locked(visible_purchases(ctx), pk, data["expectedVersion"])
    require_purchase_writer(ctx, order)
    require(order.status == "ordered", "只有已下单采购可以申请退货")
    from ..warehouse.collaboration_models import WarehousePublication
    require(not WarehousePublication.objects.filter(order=order).exists(), '已接通订单请在仓储关联原收货单发起退货', code='WAREHOUSE_RETURN_REQUIRED', status=409)
    line = find(PurchaseOrderLine, data["orderLineId"], ledger_id=order.ledger_id)
    require(line.order_id == order.pk, "采购行不属于当前订单")
    PurchaseOrderLine.objects.select_for_update(no_key=True).get(pk=line.pk)
    require(
        data["quantity"] <= return_available(line),
        "退货数量超过未占用的仓库异常额度",
        code="RETURN_QUOTA_EXCEEDED",
        status=409,
    )
    fact = warehouse_fact(line)
    result = ReturnRequest.objects.create(
        ledger=order.ledger,
        number=number("TH"),
        order=order,
        order_line=line,
        warehouse_feedback=fact,
        quantity=data["quantity"],
        reason=data["reason"],
        issue_description=data["issueDescription"],
        source_snapshot={
            "warehouse": record(fact),
            "line": record(line),
            "available": str(return_available(line)),
        },
        created_by_user_id=ctx.user_id,
    )
    # This local request reduces available contract promises. Actual warehouse
    # return facts remain factual; only a new local reduction is protected here.
    from ..workshops.contract_coverage import preserve
    from ..workshops.coverage_records import reconcile
    seen = set()
    for allocation in order.allocations.filter(order_line=line, disposition__isnull=False).select_related(
            'disposition__bom_run_line__run__task_product'):
        run = allocation.disposition.bom_run_line.run
        key = run.task_product_id, run.split_key
        if key not in seen:
            preserve(run.task_product, run.split_key)
            reconcile(ctx, run.task_product, run.split_key, reason='purchase-return-request:'+str(result.pk))
            seen.add(key)
    touch(order, ctx)
    log(ctx, result, "request_return")
    return result


def locked_return(ctx, pk, data):
    row = ReturnRequest.objects.filter(pk=pk, order__in=visible_purchases(ctx)).first()
    require(row, "退货申请不存在或无权访问", code="NOT_FOUND", status=404)
    order = row.order.__class__.objects.select_for_update(no_key=True).get(
        pk=row.order_id
    )
    require_purchase_writer(ctx, order)
    row = ReturnRequest.objects.select_for_update(no_key=True).get(pk=pk)
    check_version(row, data["expectedVersion"])
    return row


@transaction.atomic
def cancel_return(ctx, pk, data):
    row = locked_return(ctx, pk, data)
    require(not row.warehouse_return_line_id, '仓储退货依据不能从采购撤销', status=409)
    require(row.status == "requested", "已寄出或已处理的退货不能撤销")
    row.status, row.cancel_reason, row.cancelled_at = (
        "cancelled",
        data["note"],
        timezone.now(),
    )
    touch(row, ctx)
    log(ctx, row, "cancel_return", {"note": data["note"]})
    return row


@transaction.atomic
def logistics(ctx, pk, data):
    row = locked_return(ctx, pk, data)
    require(
        row.status in ["requested", "shipped", "processing"], "当前退货状态不能修改物流"
    )
    for key, field in {
        "transport": "transport",
        "carrier": "carrier",
        "trackingNumber": "tracking_number",
        "handoverContact": "handover_contact",
        "handoverPhone": "handover_phone",
        "returnAddress": "return_address",
        "freightAmount": "freight_amount",
        "freightBearer": "freight_bearer",
        "logisticsNote": "logistics_note",
        "shippedAt": "shipped_at",
    }.items():
        if key in data:
            setattr(row, field, data[key])
    if row.shipped_at:
        require(row.shipped_at <= timezone.now(), "寄出时间不能晚于现在")
        if row.status != "processing":
            row.status = "shipped"
    require(
        row.status != "shipped" or row.shipped_at is not None,
        "已寄出的退货不能清除寄出时间",
    )
    touch(row, ctx)
    log(ctx, row, "return_logistics")
    return row


@transaction.atomic
def resolve(ctx, pk, data):
    row = locked_return(ctx, pk, data)
    require(
        row.status in ["requested", "shipped", "processing"],
        "当前退货状态不能登记处理结果",
    )
    fact = None
    if data.get("warehouseFeedbackId"):
        fact = find(
            WarehouseFeedback, data["warehouseFeedbackId"], ledger_id=row.ledger_id
        )
        require(
            fact.order_line_id == row.order_line_id and fact.is_current,
            "仓库回执与退货来源不匹配",
        )
    if data["close"] and data["method"] != "refund":
        fact = fact or warehouse_fact(row.order_line)
        require(
            fact
            and fact.qualified_quantity >= row.order_line.quantity
            and fact.as_of >= row.created_at,
            "请等待处理后的仓库合格入库回执再关闭跟进",
        )
    ReturnResolution.objects.create(
        ledger=row.ledger,
        return_request=row,
        method=data["method"],
        expected_refund_amount=data.get("expectedRefundAmount"),
        note=data["note"],
        closed=data["close"],
        warehouse_feedback=fact,
        created_by_user_id=ctx.user_id,
    )
    row.status = "completed" if data["close"] else "processing"
    touch(row, ctx)
    # Completed requests intentionally retain the original abnormal quota.
    log(ctx, row, "resolve_return", {"method": data["method"], "closed": data["close"]})
    return row
