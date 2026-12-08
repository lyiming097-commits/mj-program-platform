from ..purchases.models import PurchaseOrder, PurchaseOrderLine
from ..production.models import ProductionOrder, ProductionLine
from ..tasks.models import ProcurementTask
from ..shared.services import find, touch
from ..shared.errors import require
from ..shared.serializers import wire
from .models import WarehouseFeedback


def import_warehouse(ctx, data, revision):
    kind = data["kind"]
    if kind == "purchase_receipt":
        line = find(PurchaseOrderLine, data["orderLineId"], ledger_id=data["ledgerId"])
        PurchaseOrder.objects.select_for_update(no_key=True).get(pk=line.order_id)
        line = PurchaseOrderLine.objects.select_for_update(no_key=True).get(pk=line.pk)
        require(line.order.status == "ordered", "仓库回执只能关联已下单采购")
        from .collaboration_models import WarehousePublication
        require(not WarehousePublication.objects.filter(order=line.order).exists(),
            '已接通采购的仓库事实必须由仓储协同回传，不能手工覆盖', code='WAREHOUSE_FEEDBACK_MANAGED', status=409)
        target = {"order_line": line}
    elif kind == "production_receipt":
        line = find(
            ProductionLine, data["productionLineId"], ledger_id=data["ledgerId"]
        )
        ProductionOrder.objects.select_for_update(no_key=True).get(pk=line.order_id)
        line = ProductionLine.objects.select_for_update(no_key=True).get(pk=line.pk)
        require(line.order.status != "draft", "生产草稿尚未形成执行事实")
        target = {"production_line": line}
    else:
        task = find(ProcurementTask, data["taskId"], ledger_id=data["ledgerId"])
        task = ProcurementTask.objects.select_for_update(no_key=True).get(pk=task.pk)
        require(task.received_at, "未接收采购任务不能形成出库交付事实")
        require(not WarehouseFeedback.objects.filter(task_product__task=task,
            kind='finished_issue', is_current=True).exists(),
            '已接通逐产品出库回执，不能用任务汇总快照覆盖',
            code='WAREHOUSE_FEEDBACK_MANAGED', status=409)
        target = {"task": task}
    require(
        data["qualifiedQuantity"]
        <= data["inspectedQuantity"]
        <= data["receivedQuantity"]
        and data["abnormalQuantity"] <= data["receivedQuantity"],
        "仓库数量不符合累计口径",
    )
    current = WarehouseFeedback.objects.filter(**target, is_current=True).first()
    require(
        not current or data["asOf"] >= current.as_of,
        "较新版本不能携带更早的仓库时间",
        status=409,
    )
    require(
        not current or data["sourceApp"] == current.source_app,
        "同一目标不能切换仓库事实的权威来源",
        status=409,
    )
    WarehouseFeedback.objects.filter(**target, is_current=True).update(is_current=False)
    feedback = WarehouseFeedback.objects.create(
        ledger_id=data["ledgerId"],
        kind=kind,
        **target,
        source_app=data["sourceApp"],
        external_id=data["externalId"],
        source_revision=revision,
        received_quantity=data["receivedQuantity"],
        inspected_quantity=data["inspectedQuantity"],
        qualified_quantity=data["qualifiedQuantity"],
        abnormal_quantity=data["abnormalQuantity"],
        status=data["status"],
        as_of=data["asOf"],
        source_snapshot=wire(data),
        created_by_user_id=ctx.user_id,
    )
    if kind == "purchase_receipt":
        from ..settings.timing import receipt_event
        facts = list(WarehouseFeedback.objects.filter(order_line__order=line.order, is_current=True))
        receipt_event(line.order, ctx, received=sum(row.received_quantity for row in facts),
                      inspected=sum(row.inspected_quantity for row in facts), qualified=sum(row.qualified_quantity for row in facts),
                      required=sum(row.quantity for row in line.order.lines.all()))
    if kind == "production_receipt":
        require(
            data["qualifiedQuantity"] <= line.completed_quantity,
            "仓库合格入库数不能超过生产完工事实",
        )
        line.qualified_quantity = data["qualifiedQuantity"]
        touch(line, ctx)
    elif kind == "finished_issue":
        # Legacy snapshots identify only a task. A total cannot establish which
        # products (or units) were delivered, so only a single-product task qualifies.
        products = list(task.products.all())
        required = products[0].quantity if len(products) == 1 else 0
        task.delivered_at = (
            data["asOf"]
            if data["status"] == "completed"
            and data["receivedQuantity"] >= required > 0
            else None
        )
        touch(task, ctx)
    from ..tasks.flow_timing_events import sync_warehouse
    sync_warehouse(ctx, feedback)
    return feedback
