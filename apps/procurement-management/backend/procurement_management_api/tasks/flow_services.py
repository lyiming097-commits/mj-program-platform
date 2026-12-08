from ..purchases.material_policy import policy_transaction
"""Commands for the task execution UI. All writes serialize on the task row."""
from decimal import Decimal
from django.db import transaction
from django.conf import settings
from django.utils import timezone
from ..access.permissions import visible_tasks, require_task_writer
from ..shared.errors import require
from ..shared.services import check_version, touch, signature
from ..shared.serializers import record, wire
from ..audit.services import log
from .flow_expenses import register_expense
from .finished_inbound_registration import register as register_finished_inbound
from .models import (ProcurementTask, TaskProduct, TaskArchive, TaskFlowCommand,
                     TaskFlowState, TaskTechnicalState, TaskPreparationRegistration,
                     TaskNodeRecord)


def target_for(task, data, *, product=None):
    if product is None:
        product = TaskProduct.objects.filter(task=task, pk=data["productId"]).select_related('item').first()
    require(product, "产品不属于当前任务", status=404)
    product.task = task
    split = data.get("splitKey", "")
    children = product.assembly_targets.exclude(split_key="")
    target = children.filter(split_key=split).first() if split else None
    require(not split or target, "历史执行项不存在", status=404)
    require(split or not children.exists(), "历史执行项请分别办理")
    return product, target


def execute(ctx, pk, action, data):
    require(action not in {'assembly','assembly-completion','assembly-wage','assembly-wage-change-request','assembly-inspection'},'生产执行已转到生产排程，请在生产端办理',code='PRODUCTION_EXECUTION_MOVED',status=410)
    from .execution_modes import require_product_flow
    product = None
    if action not in {"direct-purchase", "expense-confirmation", "expense"}:
        task = visible_tasks(ctx).filter(pk=pk).select_related('ledger').first()
        require(task, "对象不存在或无权访问", status=404)
        if data.get("productId"):
            from ..access.reserve_scope import products
            product = products(ctx, TaskProduct.objects.filter(task=task, pk=data["productId"])).select_related('item').first()
            require(product, "产品不属于当前任务", status=404)
            require_product_flow(product)
        else:
            require_product_flow(task)
    if action == "no-external-purchase":
        require(task.execution_mode == "product_flow", "包含辅料的需求必须制作采购单", code="EXECUTION_MODE_MISMATCH", status=409)
    finished_inbound_options = None
    if action == 'assembly-completion-inbound' and not TaskFlowCommand.objects.filter(task=task, operation_id=data['operationId']).exists():
        from ..assembly.completion_inbounds import options
        from ..warehouse.finished_inbounds.services import validate_input
        # Network reads happen before locking; the durable creation intent is local.
        validate_input(wire(data))
        finished_inbound_options = options(ctx, pk)
    if action == 'finished-inbound':
        from ..warehouse.finished_inbounds.services import creation_options, validate_input
        require(task, '对象不存在或无权访问', status=404)
        require_task_writer(ctx, task)
        if not TaskFlowCommand.objects.filter(task=task, operation_id=data['operationId']).exists():
            validate_input(wire(data))
            # Read the target binding before entering the task's transaction.
            # Replays recover the saved result even when warehouse is offline.
            finished_inbound_options = creation_options(ctx, pk)
    if action == 'preparation':
        from ..warehouse_sync.reservations.guards import current_command
        if not current_command() and data['action'] in ('stock', 'parts', 'production'):
            from ..warehouse_sync.reservations.entrypoints import confirm_preparation
            return confirm_preparation(ctx, task, data, source_product=product)
    return _execute(ctx, pk, action, data, None, finished_inbound_options=finished_inbound_options)


@policy_transaction
def _execute(ctx, pk, action, data, inventory_read, *, finished_inbound_options=None,
             local_inventory_preparation=None):
    from ..catalogs.models import Ledger
    ledger_id = visible_tasks(ctx).filter(pk=pk).values_list("ledger_id", flat=True).first()
    require(ledger_id, "对象不存在或无权访问", status=404)
    ledger = Ledger.objects.select_for_update().get(pk=ledger_id)
    task = ProcurementTask.objects.select_for_update(no_key=True).get(pk=pk)
    task.ledger = ledger
    canonical = {key: value for key, value in data.items() if key != "preOutsource" or value}
    digest = signature({"action": action, "user": ctx.user_id, "data": canonical})
    previous = TaskFlowCommand.objects.filter(task=task, operation_id=data["operationId"]).first()
    if previous:
        require(previous.signature == digest, "操作 ID 已被其他内容使用", code="IDEMPOTENCY_CONFLICT", status=409)
        return previous.result
    # Completed historical commands can still replay their result. New retired
    # payloads must never fall through to ordinary purchase generation.
    require("supplierContract" not in data, "供应商合同上传功能已移除，请使用正常采购流程",
            code="SUPPLIER_CONTRACT_UPLOAD_REMOVED", status=409)
    check_version(task, data["expectedVersion"])
    if action in {"expense-confirmation", "expense"} and ctx.can_use_business:
        pass
    elif action == "assembly-completion-inbound":
        from .execution_detail import _capabilities
        require(_capabilities(ctx, task, "assembly")["canEdit"], "无权办理装配", status=403)
    else:
        require_task_writer(ctx, task)
    require(task.received_at and task.status in {"received", "running", "partially_received"}, "任务尚未接收或已结束", status=409)
    require(not TaskArchive.objects.filter(task=task, status="completed").exists(), "已归档任务不可修改", code="ARCHIVE_IMMUTABLE", status=409)
    product = None
    if data.get("productId"):
        from .receipts import require_product_received
        from ..access.reserve_scope import products
        product = products(ctx, TaskProduct.objects.filter(task=task, pk=data["productId"])).select_related('item').first()
        require(product, "产品不属于当前任务", status=404)
        product.task = task
        require_product_received(product)
        if action not in {"direct-purchase", "expense-confirmation", "expense"}:
            from .execution_modes import require_product_flow
            require_product_flow(product)
    from contextlib import nullcontext
    from .flow_timing_batch import task_timing_batch
    with task_timing_batch(ctx, task) if action in {'preparation', 'finished-inbound'} else nullcontext():
        if action == 'preparation' and inventory_read is not None:
            from ..warehouse_sync.live_inventory import apply_inventory_read
            if local_inventory_preparation is not None:
                from ..warehouse_sync.reservations.models import WarehouseReservationOwner
                require(not WarehouseReservationOwner.objects.filter(
                    product_id=data['productId'], split_key=data['splitKey'], owner_key__startswith='bom:').exists(),
                    '存在新库存预留，请刷新库存后重试', code='WAREHOUSE_STOCK_CHANGED', status=409)
                from ..bom.models import BomRunLine
                item_ids = list(BomRunLine.objects.filter(run_id=data['runId']).exclude(item_id=None)
                                .values_list('item_id', flat=True))
                apply_inventory_read(inventory_read, prepared=local_inventory_preparation, extra_item_locks=item_ids)
            else:
                apply_inventory_read(inventory_read)
            result = prepare(ctx, task, data, inventory_read=inventory_read, source_product=product,
                             items_locked=local_inventory_preparation is not None)
        elif action == 'finished-inbound':
            result = register_finished_inbound(ctx, task, data, options=finished_inbound_options)
        elif action == "direct-purchase":
            from .direct_purchase import create
            result = create(ctx, task, data)
            from .flow_timing import sync_task
            sync_task(ctx, task, entered=("quality",))
        elif action == 'assembly-completion-inbound':
            from ..assembly.completion_recovery import recover
            result = recover(ctx, task, data, warehouse_options=finished_inbound_options)
        else:
            result = {"technical": technical, "preparation": prepare, "preparation-update": update_preparation,
                      "expense": register_expense, "expense-confirmation": confirm_expenses, "no-external-purchase": confirm_no_external}[action](ctx, task, data)
        if action == 'preparation' and data.get('action') in ('parts','production'):
            from ..production_bridge.preparation import queue_preparation
            production_state = queue_preparation(ctx, task, data)
            if production_state:
                result = {**result, 'productionRelease': production_state}
        task.refresh_from_db()
        task.ledger = ledger
        touch(task, ctx)
        result = wire({**(result or {}), "taskVersion": str(task.row_version)})
        log(ctx, task, f"task_flow_{action}", {"operationId": str(data["operationId"])})
        TaskFlowCommand.objects.create(ledger=task.ledger, task=task, operation_id=data["operationId"], signature=digest, result=result, created_by_user_id=ctx.user_id)
    return result


def technical(ctx, task, data):
    product, _ = target_for(task, data)
    row, _ = TaskTechnicalState.objects.get_or_create(task_product=product, split_key=data["splitKey"], defaults={"ledger": task.ledger, "created_by_user_id": ctx.user_id})
    setattr(row, data["field"], data["value"])
    touch(row, ctx)
    return record(row)


def prepare(ctx, task, data, *, inventory_read=None, stock_purpose=None, source_product=None, items_locked=False):
    if data['action'] == 'parts' and (settings.PRE_PURCHASE_REQUIRE_REGISTRATION or data.get('prePurchase')):
        require(data.get('prePurchase'), '零部件采购已改为预采购登记，请使用新版客户端', code='PRE_PURCHASE_REQUIRED', status=409)
    if data["action"] == "production" and any(row["action"] == "outsource" for row in data["items"]):
        require(data.get("preOutsource"), "委外已改为先登记再制单，请使用新版桌面办理", code="PRE_OUTSOURCE_REQUIRED", status=409)
        data = {**data, "items": [{**row, **({"supplierProfileId": None, "unitPrice": Decimal(0), "note": ""} if row["action"] == "outsource" else {})} for row in data["items"]]}
        if all(row["action"] == "outsource" for row in data["items"]):
            data = {**data, "handlerUserId": ctx.user_id, "registeredDate": timezone.localdate(), "note": ""}
    product, target = target_for(task, data, product=source_product)
    if data['action'] == 'parts' and data.get('prePurchase'):
        data = {**data, 'handlerUserId': ctx.user_id, 'registeredDate': timezone.localdate(), 'note': '',
                'items': [{**row, 'note': ''} for row in data['items']]}
    else:
        ctx.employee(data["handlerUserId"])
    total = target.required_quantity if target else product.quantity
    from .flow_preparation import target_capabilities, execution_item
    item = execution_item(target) if target else product.item
    # A partially called product can use purchase/production for the shortage;
    # quantities registered against the same product must never exceed demand.
    rows = list(product.preparation_registrations.filter(split_key=data["splitKey"]))
    from ..warehouse_sync.reservations.projection import stock_plan
    stock = stock_plan(product, data['splitKey'], rows)['planned']
    capability = target_capabilities(product, data["splitKey"], total, item, target=target, rows=rows, stock=stock)
    allowed = capability["actions"][data["action"]]
    require(not allowed["reason"], allowed["reason"] or "不支持当前办理方式", code="PREPARATION_ACTION_UNAVAILABLE", status=409)
    finished = sum((x.quantity for x in rows if x.action == "finished"), Decimal(0))
    material = max((x.quantity for x in rows if x.action in {"parts", "production"}), default=Decimal(0))
    planned = stock + finished + material
    if data["action"] in {"stock", "finished"}:
        planned += data["quantity"]
    else:
        planned = stock + finished + max(material, data["quantity"])
    require(planned <= total, "累计办理数量超过当前产品需求，请仅处理剩余缺口", code="PREPARATION_QUOTA_EXCEEDED", status=409)
    require(data["action"] in {"finished", "parts", "production"} or data["reserveQuantity"] == 0, "库存调用不支持额外备库")
    refs = []
    if data["action"] == "finished":
        refs = finished_purchase(ctx, task, product, target, data)
    elif data["action"] in {"parts", "production"}:
        refs = material_execution(ctx, task, product, data, inventory_read=inventory_read,
                                  task_locked=source_product is not None, items_locked=items_locked)
    details = wire({"completed": data["completed"], "requiredDate": data["requiredDate"], "unitPrice": data["unitPrice"], "supplierProfileId": data["supplierProfileId"], "items": data["items"], "purchaseOrderMode": data["purchaseOrderMode"]})
    if stock_purpose:
        details['stockPurpose'] = stock_purpose
    row = TaskPreparationRegistration.objects.create(ledger=task.ledger, task=task, task_product=product, split_key=data["splitKey"], action=data["action"], quantity=data["quantity"], reserve_quantity=data["reserveQuantity"], registered_date=data["registeredDate"], handler_user_id=data["handlerUserId"], note=data["note"], details=details, execution_refs=refs, created_by_user_id=ctx.user_id)
    if data['action'] in {'parts', 'production'}:
        from ..purchases.prepurchase_models import PrePurchase
        PrePurchase.objects.filter(pk__in=[ref['id'] for ref in refs if ref['type'] == 'pre-purchase'], registration__isnull=True).update(registration=row)
    label = '成品入库' if stock_purpose else dict(stock='库存调用', finished='成品采购', parts='零部件采购', production='车间生产')[data['action']]
    node = TaskNodeRecord.objects.create(ledger=task.ledger, task=task, node_id="purchase", kind="preparation", note=f"{product.item_name} · {label} {data['quantity']} {target.unit if target else product.unit}；{data['note']}", result_object={"registrationId": str(row.pk)}, created_by_user_id=ctx.user_id)
    row.node_record = node
    row.save(update_fields=["node_record"])
    return {**record(row), "recordId": str(node.pk), "recordVersion": str(node.row_version)}


def finished_purchase(ctx, task, product, target, data):
    from .responsibility import product_purchaser
    from ..purchases.draft_services import save_purchase
    from ..purchases.models import PurchaseAllocation
    from ..catalogs.models import Item
    # A split item has its own catalog identity; never bind a child's code to
    # its parent's item or silently fabricate a material master record.
    from .flow_preparation import execution_item
    item = product.item if not target else execution_item(target)
    require(item, "请先匹配有效采购物料档案")
    require(data["supplierProfileId"] and data["requiredDate"], "请指定供应商和到货日期")
    line = {"itemId": item.pk, "itemCode": item.code, "itemName": item.name, "model": item.model, "brand": item.brand, "unit": item.unit, "quantity": data["quantity"] + data["reserveQuantity"], "unitPrice": data["unitPrice"], "extraStockQuantity": data["reserveQuantity"], "note": data["note"]}
    from ..purchases.material_policy import direct_buyer
    order = save_purchase(ctx, {"ledgerId": task.ledger_id, "kind": "purchase", "purpose": "task", "buyerUserId": direct_buyer(item.pk, product_purchaser(ctx, product), ctx), "supplierProfileId": data["supplierProfileId"], "requiredDate": data["requiredDate"], "header": {}, "note": data["note"], "lines": [line]})
    saved = order.lines.get()
    PurchaseAllocation.objects.create(ledger=task.ledger, order=order, order_line=saved, task=task, task_product=product, quantity=data["quantity"], created_by_user_id=ctx.user_id)
    return [{"type": "purchase", "id": str(order.pk), "lineId": str(saved.pk), "number": order.number}]


def material_execution(ctx, task, product, data, *, inventory_read=None, task_locked=False, items_locked=False):
    from ..bom.models import BomRun
    from ..bom.disposition_services import confirm
    from ..purchases.models import PurchaseOrder, PurchaseOrderLine
    from ..production.models import ProductionOrder
    pre_purchase = data['action'] == 'parts' and data.get('prePurchase') or data['action'] == 'production' and data.get('preOutsource')
    require(data["runId"] and data["runVersion"] and data["items"], "请先获取当前产品 BOM，并选择待办理物料")
    query = BomRun.objects
    if pre_purchase and task_locked:
        query = query.select_for_update(no_key=True)
    run = query.filter(pk=data["runId"], task_product=product, split_key=data["splitKey"]).defer('bom_source_snapshot').first()
    require(run, "BOM 不属于当前产品", status=404)
    allowed = {"purchase", "reserve"} if data["action"] == "parts" else {"production", "outsource"}
    require(all(x["action"] in allowed for x in data["items"]), "物料分流方式与办理入口不符")
    run.task_product = product
    selected = {str(line.pk): line for line in run.lines.order_by('line_no')}
    if pre_purchase and task_locked and not items_locked:
        from ..inventory.warehouse_plans import lock_items
        lock_items([line.item_id for line in selected.values() if line.item_id])
    for row in data["items"]:
        line = selected.get(str(row["runLineId"]))
        require(line, "物料不属于当前 BOM")
        if data['action'] != 'parts' and inventory_read is None:
            require(row["quantity"] <= line.quantity * data["quantity"] / run.product_quantity, "物料数量超过当前产品剩余缺口")
        if row['action'] == 'outsource':
            require(pre_purchase and inventory_read is not None, '请刷新实时库存后登记委外', code='PRE_OUTSOURCE_REQUIRED', status=409)
    items = data['items']
    locked = pre_purchase and task_locked
    basis = {} if locked else None
    if inventory_read is not None:
        from .parts_planning import confirmation_items
        items = confirmation_items(run, data, inventory_read, lock=not locked,
                                   loaded=list(selected.values()), validated_basis=basis)
    if data['action'] == 'production':
        from .production_registration import require_changed_plan
        require_changed_plan(selected, items)
    commercial = {"supplierProfileId", "unitPrice", "requiredDate"}
    from .preparation_purchases import creation_groups, save_commercial
    confirmation = [{k: v for k, v in row.items() if k not in commercial} for row in items]
    registered = []
    confirm(ctx, run.pk, {"expectedVersion": data["runVersion"], "items": confirmation, "note": data["note"]}, inventory_read=inventory_read, purchase_groups=None if pre_purchase else creation_groups(data, items),
        pre_purchase={str(row['runLineId']): row for row in items if row['action'] in {'purchase', 'outsource'}} if pre_purchase else None,
        registered=registered, locked_run=run if locked else None,
        locked_lines=selected if locked else None, validated_basis=basis)
    for row, saved in zip(items, confirmation):
        if saved.get('_purchaseLineId'):
            row['_purchaseLineId'] = saved['_purchaseLineId']
    registration_refs = []
    if pre_purchase:
        registration_refs = [{'type': 'pre-purchase', 'kind': row.kind, 'id': str(row.pk),
                              'runLineId': str(row.disposition.bom_run_line_id)}
                             for row in sorted(registered, key=lambda row: (row.created_at, row.pk))]
        if data['action'] == 'parts':
            return registration_refs
    if not pre_purchase:
        save_commercial(ctx, task, items, data["note"])
    # The existing BOM command owns inventory, production and contract writes.
    from ..bom.disposition_services import disposition_source
    current_sources = {disposition_source(line): str(line.pk) for line in selected.values()}
    purchase_lines = list(PurchaseOrderLine.objects.filter(disposition__source_key__in=current_sources).exclude(
        order__status__in=['cancelled', 'merged']).select_related('order', 'disposition').order_by('-created_at', '-pk'))
    written_ids = {row.get('_purchaseLineId') for row in items}
    purchase_lines.sort(key=lambda line: str(line.pk) not in written_ids)
    production = ProductionOrder.objects.filter(disposition__bom_run_line__run=run).exclude(status='cancelled')
    # References include existing contracts. The clicked material must be located
    # by its BOM position rather than reference order or repeated material code.
    return registration_refs + [{"type": "purchase", "id": str(line.order_id), "number": line.order.number,
             "lineId": str(line.pk), "runLineId": current_sources[line.disposition.source_key]}
            for line in purchase_lines] + [{"type": "production", "id": str(x.pk), "number": x.number} for x in production]


def confirm_expenses(ctx, task, data):
    from .closeout_projection import facts, outbound
    if data["confirmed"]:
        message = "全部需求完成出库后才能确认辅费登记"
        require(outbound(task, facts(task)["warehouse"]), message, status=409)
    state, _ = TaskFlowState.objects.get_or_create(task=task, defaults={"ledger": task.ledger, "created_by_user_id": ctx.user_id})
    state.expense_confirmed_at = timezone.now() if data["confirmed"] else None
    state.expense_confirmed_by_user_id = ctx.user_id if data["confirmed"] else ""
    touch(state, ctx)
    return record(state)


def confirm_no_external(ctx, task, data):
    from ..purchases.models import PurchaseOrder
    require(not PurchaseOrder.objects.filter(allocations__task=task).exclude(status="cancelled").exists(), "任务存在外部采购单，不能确认无外部采购")
    require(not task.products.filter(bom_runs__lines__dispositions__action__in=["purchase", "outsource"]).exists(), "任务存在外采物料，不能确认无外部采购")
    state, _ = TaskFlowState.objects.get_or_create(task=task, defaults={"ledger": task.ledger, "created_by_user_id": ctx.user_id})
    state.no_external_purchase = data["confirmed"]
    state.no_external_confirmed_by_user_id = ctx.user_id if data["confirmed"] else ""
    touch(state, ctx)
    return record(state)


def update_preparation(ctx, task, data):
    from ..access.reserve_scope import products
    visible = products(ctx, TaskProduct.objects.filter(task=task))
    row = TaskPreparationRegistration.objects.select_for_update().filter(
        task_product__in=visible, task=task, pk=data["registrationId"]).first()
    require(row, "执行登记不存在", status=404)
    check_version(row, data["registrationVersion"])
    require(row.action != 'parts', '预采购登记信息仅供历史查看，不支持修改', code='PRE_PURCHASE_METADATA_READ_ONLY', status=409)
    ctx.employee(data["handlerUserId"])
    row.handler_user_id, row.registered_date, row.note = data["handlerUserId"], data["registeredDate"], data["note"]
    if "completed" in data:
        row.details["completed"] = data["completed"]
    touch(row, ctx)
    node = TaskNodeRecord.objects.create(ledger=task.ledger, task=task, node_id="purchase", kind="preparation-update",
        note=f"更新备料执行登记：{row.note}", result_object={"registrationId":str(row.pk)}, created_by_user_id=ctx.user_id)
    return {**record(row), "recordId":str(node.pk), "recordVersion":str(node.row_version)}
