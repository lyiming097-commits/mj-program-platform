from ..shared.errors import require
from ..shared.services import number, touch, line_total
from ..inventory.models import (
    WarehouseInventoryFact,
    InventoryReservation,
    InventoryTransferRequest,
)
from ..inventory.warehouse_plans import lock_items, require_resolved
from ..warehouse_sync.reservations.credits import prepared_quantity
from ..purchases.models import PurchaseOrder, PurchaseOrderLine, PurchaseAllocation
from ..production.models import ProductionOrder, ProductionLine


def update_execution(ctx, disposition, line, source_snapshot=None, *, purchase_groups=None):
    require(disposition.action != "outsource", "委外必须先登记，再从单据制作生成委外单", code="PRE_OUTSOURCE_REQUIRED", status=409)
    quantity = disposition.quantity
    extra = disposition.extra_stock_quantity
    total = quantity + extra
    if disposition.action == 'reserve' and isinstance(source_snapshot, list):
        # Stock-aware parts purchasing can cover a single BOM line from several
        # allowed warehouses. Keep each plan bound to its exact current snapshot.
        require(sum((row['quantity'] for row in source_snapshot), total-total) == total, '库存计划数量与分流数量不一致')
        require(len({str(row['snapshotId']) for row in source_snapshot}) == len(source_snapshot), '同一库存来源不能重复分配')
        lock_items([line.item_id])
        require_resolved([line.item_id])
        disposition.reservations.filter(status='planned').update(status='released')
        for row in source_snapshot:
            snapshot = WarehouseInventoryFact.objects.select_for_update(no_key=True).filter(pk=row['snapshotId']).first()
            require(snapshot, '库存来源不存在，请刷新', code='SNAPSHOT_STALE', status=409)
            require(snapshot.is_current and snapshot.allocatable and snapshot.item_id == line.item_id,
                    '库存快照已变化，请重新核对', code='SNAPSHOT_STALE', status=409)
            prepared = prepared_quantity(disposition, snapshot)
            require(row['quantity'] > 0 and row['quantity'] <= prepared,
                    '库存可分配量不足，请刷新库存', code='STOCK_PLAN_EXCEEDED', status=409)
            InventoryReservation.objects.create(ledger=line.ledger, disposition=disposition,
                warehouse_fact=snapshot, quantity=row['quantity'], created_by_user_id=ctx.user_id)
        return
    if disposition.action == "purchase":
        existing = (
            PurchaseOrderLine.objects.filter(disposition=disposition)
            .select_related("order")
            .first()
        )
        if existing:
            order = PurchaseOrder.objects.select_for_update(no_key=True).get(
                pk=existing.order_id
            )
            require(not order.merge_sources.exists() and order.lines.count() == 1,
                    "该物料属于多行或合并采购单，不能重新分流覆盖，请在采购单中核对", code="MERGED_EXECUTION_LOCKED", status=409)
            require(
                order.status in ["draft", "returned", "cancelled"]
                and not order.ordered_at
                and not order.reviews.filter(
                    status__in=["pending", "approved"]
                ).exists(),
                "已提交或下单的执行单不能被重新分流覆盖",
                code="EXECUTION_LOCKED",
                status=409,
            )
            order.status = "draft"
            existing.quantity, existing.extra_stock_quantity = (
                total,
                extra,
            )
            existing.line_amount = line_total(
                total, existing.unit_price, maximum="999999999999.99"
            )
            existing.save()
            order.generated_contract = None
            touch(order, ctx)
            require(
                not existing.allocations.exclude(
                    task_product=line.run.task_product
                ).exists(),
                "该采购草稿另有任务分配，请在采购单中核对后调整",
            )
            existing.allocations.all().delete()
        else:
            from ..tasks.responsibility import product_purchaser
            from ..purchases.material_policy import direct_buyer
            buyer = direct_buyer(line.item_id, product_purchaser(ctx, line.run.task_product), ctx)
            group = purchase_groups.get(str(line.pk)) if purchase_groups is not None else None
            group_key = group["key"] if group else None
            grouped_order = purchase_groups.get(group_key) if group else None
            require(not grouped_order or grouped_order.buyer_user_id == buyer,
                    "同一采购单须使用同一采购负责人", code="PURCHASE_BUYER_MISMATCH", status=409)
            order = grouped_order or PurchaseOrder.objects.create(
                ledger=line.ledger,
                number=number("CGHT"),
                kind="purchase",
                purpose="task",
                required_date=line.run.task_product.task.procurement_target_date,
                target_date_snapshot={"source": "task", **line.run.task_product.task.target_date_snapshot} if line.run.task_product.task.target_date_snapshot else {},
                buyer_user_id=buyer,
                created_by_user_id=ctx.user_id,
            )
            if not grouped_order:
                from ..purchases.templates import freeze_template
                from ..settings.timing import enter_node
                freeze_template(order, {})
                order.save(update_fields=["header"])
                enter_node(order, "quote", ctx)
                if group:
                    purchase_groups[group_key] = order
            existing = PurchaseOrderLine.objects.create(
                ledger=line.ledger,
                order=order,
                line_no=order.lines.count() + 1,
                disposition=disposition,
                item=line.item,
                item_code=line.item_code,
                item_name=line.item_name,
                model=line.model,
                brand=line.brand,
                unit=line.unit,
                quantity=total,
                extra_stock_quantity=extra,
                required_date=order.required_date,
                created_by_user_id=ctx.user_id,
            )
        from ..purchases.material_policy import freeze_order
        freeze_order(ctx, order)
        for kind, qty in [
            ("task", quantity),
            ("extra_stock", extra),
        ]:
            if qty > 0:
                PurchaseAllocation.objects.create(
                    ledger=line.ledger,
                    order=order,
                    order_line=existing,
                    task=line.run.task_product.task,
                    task_product=line.run.task_product,
                    disposition=disposition,
                    quantity=qty,
                    allocation_kind=kind,
                    created_by_user_id=ctx.user_id,
                )
        return existing
    elif disposition.action == "production":
        production = (
            ProductionOrder.objects.select_for_update(no_key=True)
            .filter(disposition=disposition)
            .first()
        )
        if production:
            require(
                production.status in ["draft", "cancelled"]
                and not production.external_revision
                and production.progress_authority != "local",
                "生产任务已执行，不能覆盖",
                code="EXECUTION_LOCKED",
                status=409,
            )
            production.status = "draft"
            production.lines.update(quantity=total)
            touch(production, ctx)
        else:
            production = ProductionOrder.objects.create(
                ledger=line.ledger,
                number=number("SC"),
                disposition=disposition,
                task=line.run.task_product.task,
                required_date=line.run.task_product.task.procurement_target_date,
                target_date_snapshot={"source": "task", **line.run.task_product.task.target_date_snapshot} if line.run.task_product.task.target_date_snapshot else {},
                created_by_user_id=ctx.user_id,
            )
            ProductionLine.objects.create(
                ledger=line.ledger,
                order=production,
                item=line.item,
                item_code=line.item_code,
                item_name=line.item_name,
                model=line.model,
                brand=line.brand,
                unit=line.unit,
                quantity=total,
                created_by_user_id=ctx.user_id,
            )
    elif disposition.action in ["reserve", "transfer"]:
        require(
            source_snapshot
            and line.item_id == source_snapshot.item_id
            and source_snapshot.is_current,
            "请指定物料对应的当前仓库快照",
        )
        lock_items([line.item_id])
        require_resolved([line.item_id])
        snapshot = WarehouseInventoryFact.objects.select_for_update(no_key=True).get(pk=source_snapshot.pk)
        require(snapshot.is_current and snapshot.allocatable, "库存来源已变化，请刷新", code="SNAPSHOT_STALE", status=409)
        prepared = prepared_quantity(disposition, snapshot)
        require(total <= prepared,
                "库存可分配量不足，请刷新后核对", code="STOCK_PLAN_EXCEEDED", status=409)
        if disposition.action == 'reserve':
            disposition.reservations.filter(status='planned').update(status='released')
            InventoryReservation.objects.create(ledger=line.ledger, disposition=disposition,
                warehouse_fact=snapshot, quantity=total, created_by_user_id=ctx.user_id)
        else:
            disposition.transfers.filter(status='planned').update(status='cancelled')
            InventoryTransferRequest.objects.create(ledger_id=disposition.target_ledger_id, target_ledger=line.ledger,
                item=line.item, disposition=disposition, warehouse_fact=snapshot, quantity=total, note=disposition.note,
                created_by_user_id=ctx.user_id)
