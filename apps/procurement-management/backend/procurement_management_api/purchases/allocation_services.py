from .material_policy import policy_transaction, freeze_order
from decimal import Decimal
from django.db import transaction
from django.db.models import Sum
from ..tasks.models import TaskProduct
from ..bom.models import MaterialDisposition
from ..access.permissions import (
    visible_purchases,
    visible_tasks,
    require_purchase_writer,
)
from ..shared.services import get_locked, touch, find
from ..shared.errors import require
from ..audit.services import log
from .models import PurchaseOrderLine, PurchaseAllocation


def validate_allocations(order):
    for line in order.lines.all():
        rows = line.allocations.all()
        task_qty = rows.filter(allocation_kind="task").aggregate(v=Sum("quantity"))[
            "v"
        ] or Decimal(0)
        stock_qty = rows.filter(allocation_kind="extra_stock").aggregate(
            v=Sum("quantity")
        )["v"] or Decimal(0)
        for allocation in rows.select_related(
            "task_product", "disposition__bom_run_line"
        ):
            source = (
                allocation.disposition.bom_run_line
                if allocation.disposition_id
                else allocation.task_product
            )
            require(
                (line.item_id or line.item_code, line.unit)
                == (source.item_id or source.item_code, source.unit),
                "分配来源的物料或单位与采购行不一致",
            )
        require(
            task_qty <= line.quantity - line.extra_stock_quantity
            and stock_qty <= line.extra_stock_quantity,
            "任务或额外备库分配超过采购额度",
            code="ALLOCATION_EXCEEDED",
        )


@policy_transaction
def allocate(ctx, pk, data):
    order = get_locked(visible_purchases(ctx), pk, data["expectedVersion"])
    require_purchase_writer(ctx, order)
    freeze_order(ctx, order)
    require(order.status in ["draft", "returned"], "已提交审批或下单的合同不能编辑")
    require(not order.merge_sources.exists(), "已合并采购单的来源分配只读，不能重新分配", code="MERGED_EXECUTION_LOCKED", status=409)
    # Every writer locks products in the same order, across different purchase orders.
    product_ids = sorted({str(x["taskProductId"]) for x in data["items"]})
    list(
        TaskProduct.objects.select_for_update(no_key=True)
        .filter(pk__in=product_ids)
        .order_by("pk")
    )
    require(order.document_origin != 'pre_purchase', '预采购来源分配只读，请在单据制作撤销后重新制单', status=409)
    require(not any(row.get('dispositionId') and MaterialDisposition.objects.filter(pk=row['dispositionId'], pre_purchases__isnull=False).exists() for row in data['items']),
        '零部件采购须从预采购余额制单', code='PRE_PURCHASE_REQUIRED', status=409)
    order.allocations.all().delete()
    seen = set()
    for row in data["items"]:
        line = find(PurchaseOrderLine, row["orderLineId"], ledger_id=order.ledger_id)
        require(line.order_id == order.pk, "采购行不属于当前单据")
        task = (
            visible_tasks(ctx)
            .filter(pk=row["taskId"], ledger_id=order.ledger_id)
            .first()
        )
        require(task and task.received_at, "关联任务必须已接收且可访问")
        product = find(TaskProduct, row["taskProductId"], ledger_id=order.ledger_id)
        require(product.task_id == task.pk, "产品不属于关联任务")
        from ..tasks.receipts import require_product_received
        require_product_received(product)
        if product.execution_mode == "direct_purchase":
            assignment = task.assignments.filter(task_product=product).first()
            require(assignment and (order.buyer_user_id == assignment.purchaser_user_id or any(entry.get('itemId') == str(product.item_id) and entry.get('recipientUserId') == order.buyer_user_id for entry in order.material_purchasing_snapshot.get('lines', []))),
                    "采购单负责人必须与辅料明细采购负责人一致", status=409)
            ctx.require_business()
            require(not row.get("dispositionId") and not line.disposition_id,
                    "辅料直接采购不支持 BOM 分流")
        disposition = (
            find(MaterialDisposition, row["dispositionId"], ledger_id=order.ledger_id)
            if row.get("dispositionId")
            else line.disposition
        )
        if disposition:
            require(
                disposition.bom_run_line.run.task_product_id == product.pk
                and disposition.action in ["purchase", "outsource"],
                "分流与任务产品不匹配",
            )
            require(
                (
                    disposition.bom_run_line.item_id
                    or disposition.bom_run_line.item_code,
                    disposition.bom_run_line.unit,
                )
                == (line.item_id or line.item_code, line.unit),
                "采购物料与分流物料不一致",
            )
        else:
            require(
                (product.item_id or product.item_code, product.unit)
                == (line.item_id or line.item_code, line.unit),
                "采购物料与任务产品不一致",
            )
        key = (str(line.pk), str(product.pk), row["allocationKind"])
        require(key not in seen, "任务产品分配重复")
        seen.add(key)
        if row["allocationKind"] == "task":
            previous = PurchaseAllocation.objects.filter(
                task_product=product, allocation_kind="task"
            ).exclude(order__status="cancelled")
            if product.execution_mode == "direct_purchase":
                previous = previous.exclude(order__status="merged")
            previous = (
                previous.filter(disposition=disposition)
                if disposition
                else previous.filter(disposition__isnull=True)
            )
            used = previous.aggregate(v=Sum("quantity"))["v"] or Decimal(0)
            require(
                used + row["quantity"]
                <= (disposition.quantity if disposition else product.quantity),
                "任务需求已被其他采购分配占用",
                code="DEMAND_EXCEEDED",
            )
        PurchaseAllocation.objects.create(
            ledger=order.ledger,
            order=order,
            order_line=line,
            task=task,
            task_product=product,
            disposition=disposition,
            quantity=row["quantity"],
            allocation_kind=row["allocationKind"],
            created_by_user_id=ctx.user_id,
        )
    validate_allocations(order)
    from ..settings.purchase_policy import derive_target
    derive_target(order)
    order.generated_contract = None
    touch(order, ctx)
    log(ctx, order, "allocate")
    return order
