"""Stock-aware quantities and inventory plans for the parts purchase form."""
from decimal import Decimal, ROUND_DOWN

from django.db import transaction
from django.db.models import Sum

from ..bom.calculation_services import prepare_source, _resolve_items, _calculate
from ..bom.disposition_services import disposition_source
from ..bom.models import MaterialDisposition
from ..bom.material_requirements import purchase_lines, planned_quantities
from ..bom.queries import run_detail
from ..inventory.models import WarehouseInventoryFact, InventoryReservation, InventoryTransferRequest
from ..inventory.warehouse_plans import lock_items, require_resolved, stock_record, planned_by_fact
from ..inventory.queries import available
from ..shared.errors import require
from ..shared.services import signature
from ..warehouse_sync.live_inventory import read_inventory, apply_inventory_read
from ..warehouse_sync.reservations.credits import attach_credits, held_for

ZERO, STEP = Decimal(0), Decimal('0.000001')


def parts_lines(run):
    # The reverse manager binds the existing run; joining it would repeat its full
    # BOM JSON once for every line.
    lines = list(run.lines.order_by('line_no'))
    return purchase_lines(lines)


def inventory_plan(run, product_quantity, read, *, lines=None, scope='parts', demands=None,
                   stocks=None, plans=None, include_demands=False):
    """Expose free stock separately from the current line's replaceable stock plan."""
    if lines is None:
        from .outsourcing_planning import has_outsourcing, inventory_plan as supply_plan
        if has_outsourcing(run):
            return supply_plan(run, product_quantity, read, scope=scope)[0]
    leaves = parts_lines(run) if lines is None else lines
    snapshots = stocks if stocks is not None else list(WarehouseInventoryFact.objects.filter(
        pk__in=read['factIds'], item_id__in=[row.item_id for row in leaves],
        is_current=True, warehouse_external_id__in=read['warehouseIds']).order_by('warehouse_external_id', 'pk'))
    require_resolved([line.item_id for line in leaves])
    by_item = {}
    for snapshot in snapshots:
        by_item.setdefault(snapshot.item_id, []).append(snapshot)
    rows = []
    demands = planned_quantities(run, product_quantity) if demands is None else demands
    plans = planned_by_fact([stock.pk for stock in snapshots]) if plans is None else plans
    sources = {line.pk: disposition_source(line) for line in leaves}
    own_quantities = {row['disposition__source_key']: row['quantity_total'] for row in
        InventoryReservation.objects.filter(disposition__source_key__in=sources.values(),
            disposition__action='reserve', status='planned', warehouse_reservation__isnull=True,
            warehouse_fact_id__in=read['factIds']).values('disposition__source_key').annotate(quantity_total=Sum('quantity'))}
    for line in leaves:
        stocks = by_item.get(line.item_id, [])
        own_quantity = own_quantities.get(sources[line.pk], ZERO)
        own_quantity += sum((held_for(read, {'bom:' + sources[line.pk]}, stock) for stock in stocks), ZERO)
        warehouse_quantity = sum((available(row) for row in stocks), ZERO)
        free = sum((max(ZERO, available(row) - plans.get(row.pk, ZERO)).quantize(STEP, rounding=ROUND_DOWN) for row in stocks), ZERO)
        demand = demands[line.pk]
        rows.append({'lineId': str(line.pk), 'itemId': str(line.item_id), 'quantity': str(demand),
                     'dispositionSourceKey': sources[line.pk],
                     'warehouseAvailableQuantity': str(warehouse_quantity), 'freeQuantity': str(free),
                     'ownPlannedQuantity': str(own_quantity), 'positions': [stock_record(stock,
                         planned_quantity=plans.get(stock.pk, ZERO)) for stock in stocks]})
    # Include local plans as well as warehouse revisions: another task can take stock
    # without changing warehouse on-hand. Browser-provided numbers are never trusted.
    identities = WarehouseInventoryFact.objects.filter(item_id__in=by_item,
        warehouse_external_id__in=read['warehouseIds'])
    reservations = list(InventoryReservation.objects.filter(warehouse_fact__in=identities, status='planned').order_by('pk').values_list('pk', 'quantity'))
    transfers = list(InventoryTransferRequest.objects.filter(warehouse_fact__in=identities, status='planned').order_by('pk').values_list('pk', 'quantity'))
    digest = signature({'scope': read['scopeSignature'], 'stocks': [(row.pk, row.source_revision, row.qualified_on_hand, row.reserved_quantity, row.business_reserved_quantity, row.available_quantity) for row in snapshots],
                        'credits':read.get('reservationCredits', []), 'reservations': reservations, 'transfers': transfers})
    result = {'scope': 'all-companies', 'signature': digest, 'checkedAt': read['checkedAt'], 'rows': rows}
    if include_demands:
        result['demands'] = {str(line_id): str(value) for line_id, value in demands.items()}
    return result


def preview(ctx, data):
    """Fetch fresh BOM and targeted warehouse inventory before taking write locks."""
    source = prepare_source(ctx, data)
    rows, issues = _resolve_items(source, lock=False)
    require(not issues, issues[0]['message'] if issues else '', code='BOM_MATERIAL_INVALID', status=409)
    require(rows, '产品档案中没有有效 BOM，不能计算采购数量', code='MISSING_BOM', status=409)
    items = [row['itemId'] for row in rows if row['sourceType'] in ('buy', 'purchase', 'outsource')]
    # A valid BOM may contain only self-made or outsourced components. It still
    # needs a preview even when there are no materials to purchase directly.
    items = items or [row['itemId'] for row in rows]
    read = read_inventory(ctx_ledger(ctx, data), items)
    from .models import TaskProduct
    attach_credits(read, TaskProduct.objects.get(pk=data['taskProductId']), data.get('splitKey', ''),
        preserve_executed=any(row['sourceType'] == 'outsource' for row in rows))
    apply_inventory_read(read)
    with transaction.atomic():
        run = _calculate(ctx, data, source)
        quantity = data.get('planningQuantity') or run.product_quantity
        require(quantity <= run.product_quantity, '本次配套产品数量超过订单需求')
        result = run_detail(run, ctx, workbench=data.get('projection') == 'workbench')
        scope = data.get('planningScope', 'parts')
        result['inventory'] = inventory_plan(run, quantity, read, scope=scope, include_demands=scope == 'parts')
        if scope == 'parts':
            unit_usage = {row['sourceNodeId']: row['quantity'] for row in source['rows']}
            for line in result['lines']:
                if line['sourceNodeId'] in unit_usage:
                    line['bomUnitUsage'] = unit_usage[line['sourceNodeId']]
    return result


def ctx_ledger(ctx, data):
    from ..bom.calculation_services import authorize_product
    return authorize_product(ctx, data)[1].ledger_id


def prepare_read(ctx, task, data, *, target=None, bom_run=None):
    """Authorize and identify the BOM before any warehouse network request."""
    from ..access.permissions import require_task_writer
    from ..bom.models import BomRun
    from ..shared.services import check_version
    from .flow_services import target_for
    from .receipts import require_product_received
    if target is None:
        require_task_writer(ctx, task)
        check_version(task, data['expectedVersion'])
        target = target_for(task, data)
    product, _ = target
    require_product_received(product)
    run = bom_run if bom_run is not None else BomRun.objects.filter(
        pk=data['runId'], task_product=product, split_key=data['splitKey']).defer('bom_source_snapshot').first()
    require(run, 'BOM 不属于当前产品', status=404)
    check_version(run, data['runVersion'])
    require(data.get('inventorySignature'), '请重新打开零部件采购，读取实时库存后再提交', code='LIVE_INVENTORY_REQUIRED', status=409)
    from .outsourcing_planning import planning_lines
    all_lines = list(run.lines.order_by('line_no'))
    outsourcing = any(row.source_type == 'outsource' for row in all_lines)
    lines = planning_lines(run, lines=all_lines) if outsourcing else purchase_lines(all_lines)
    return attach_credits(read_inventory(task.ledger_id, [row.item_id for row in lines]), product, data['splitKey'],
        preserve_executed=outsourcing)


def confirmation_items(run, data, read, *, lock=True, loaded=None, validated_basis=None):
    loaded = list(run.lines.order_by('line_no')) if loaded is None else loaded
    if any(line.source_type == 'outsource' for line in loaded):
        from .outsourcing_confirmation import confirmation_items as supply_items
        return supply_items(run, data, read, lock=lock, loaded=loaded, validated_basis=validated_basis)
    leaves = purchase_lines(loaded)
    if lock:
        lock_items([line.item_id for line in leaves])
    inventory = inventory_plan(run, data['quantity'], read, lines=leaves)
    require(inventory['signature'] == data['inventorySignature'],
            '仓储库存或其他任务占用已变化，请刷新库存并核对采购数量后再保存', code='WAREHOUSE_STOCK_CHANGED', status=409)
    values = {row['lineId']: row for row in inventory['rows']}
    selected = {str(row['runLineId']): row for row in data['items']}
    require(len(selected) == len(data['items']), '零部件不能重复选择')
    lines = [line for line in leaves if str(line.pk) in selected]
    require(len(lines) == len(selected), '请选择当前 BOM 中需要采购的生产材料或外购零部件')
    old_reservations = {row.source_key: row for row in MaterialDisposition.objects.filter(
        source_key__in=[disposition_source(line) for line in lines], action='reserve')}
    old_ids = [row.pk for row in old_reservations.values()]
    # Release only selected lines' old plans, so unselected lines retain their stock.
    require(not InventoryReservation.objects.filter(disposition_id__in=old_ids).exclude(
        status__in=['planned', 'released']).exists(),
        '库存计划已执行，请在关联单据核对，不能重新计算', code='EXECUTION_LOCKED', status=409)
    query = WarehouseInventoryFact.objects.select_for_update(no_key=True) if lock else WarehouseInventoryFact.objects.all()
    stocks = list(query.filter(pk__in=read['factIds'], item_id__in={line.item_id for line in lines},
        is_current=True, warehouse_external_id__in=read['warehouseIds']).order_by('warehouse_external_id', 'pk'))
    plans = planned_by_fact([stock.pk for stock in stocks])
    own = {row['warehouse_fact_id']: row['quantity_total'] for row in InventoryReservation.objects.filter(
        warehouse_fact_id__in=[stock.pk for stock in stocks], disposition_id__in=old_ids, status='planned',
        warehouse_reservation__isnull=True).values('warehouse_fact_id').annotate(quantity_total=Sum('quantity'))}
    owner_keys = {'bom:' + disposition_source(line) for line in lines}
    budgets = {line.item_id: [] for line in lines}
    for stock in stocks:
        budgets[stock.item_id].append([stock, max(ZERO, available(stock)-plans.get(stock.pk, ZERO)
            +held_for(read, owner_keys, stock)+own.get(stock.pk, ZERO)).quantize(STEP, rounding=ROUND_DOWN)])
    result = []
    for line in lines:
        row, value = selected[str(line.pk)], values[str(line.pk)]
        require(row['action'] in ('purchase', 'reserve'), '零部件采购仅支持采购缺口或保存到料库存计划')
        require(row['quantity'] == Decimal(value['quantity']), 'BOM 需求数量已变化，请刷新后核对', code='BOM_SOURCE_CHANGED', status=409)
        remaining, allocated = row['quantity'], []
        for budget in budgets[line.item_id]:
            take = min(remaining, budget[1])
            if take:
                allocated.append({'snapshotId': str(budget[0].pk), 'quantity': take})
                budget[1] -= take
                remaining -= take
        if allocated:
            result.append({'runLineId': line.pk, 'action': 'reserve', 'quantity': row['quantity']-remaining,
                           'extraStockQuantity': ZERO, 'note': row['note'], '_stockAllocations': allocated,
                           '_preservePurchase': row['action'] == 'reserve'})
        if row['action'] == 'reserve':
            require(not row['extraStockQuantity'] and not remaining,
                '材料尚未全部到位，不能保存到料库存计划；请先完成采购入库', code='MATERIAL_NOT_READY', status=409)
            continue
        if remaining + row['extraStockQuantity'] > ZERO:
            require(row['requiredDate'], '请填写预采购需求日期')
            if not data.get('prePurchase'):
                require(row['supplierProfileId'], '请为外采物料选择供应商')
            result.append({**row, 'quantity': remaining})
    return result
