"""Validate the preview, then submit stock dependencies and only the supply gap."""
from decimal import Decimal

from ..bom.disposition_services import disposition_source
from ..bom.supply_rules import execution_lines, validate_effective_demand
from ..inventory.warehouse_plans import lock_items
from ..shared.errors import require
from .outsourcing_planning import inventory_plan, planning_lines, planning_basis

ZERO = Decimal(0)


def confirmation_items(run, data, read, *, lock=True, loaded=None, validated_basis=None):
    scope = 'production' if data['action'] == 'production' else 'parts'
    loaded = list(run.lines.order_by('line_no')) if loaded is None else loaded
    if lock:
        lock_items([line.item_id for line in planning_lines(run, lines=loaded)])
    basis = planning_basis(run, data['quantity'], read, lines=loaded)
    declaration = inventory_plan(run, data['quantity'], read, scope=scope, basis=basis)[0]
    require(declaration['signature'] == data.get('inventorySignature'),
        'BOM、仓储库存或合同占用已变化，请刷新并核对本次加工及用料数量',
        code='WAREHOUSE_STOCK_CHANGED', status=409)
    lines = {str(line.pk): line for line in loaded}
    selected = {str(row['runLineId']): row for row in data['items']}
    require(len(selected) == len(data['items']), '同一物料不能重复选择')
    valid = {str(line.pk) for line in execution_lines(list(lines.values()),
        {'make', 'outsource'} if scope == 'production' else {'buy', 'purchase'})}
    require(set(selected) <= valid, '请选择当前供料范围内的有效 BOM 物料')
    for key, row in selected.items():
        require(row['action'] in ({'production', 'outsource'} if scope == 'production' else {'purchase', 'reserve'}),
            '分流方式与办理入口不符')
        if scope == 'production':
            require(row['action'] == ('outsource' if lines[key].source_type == 'outsource' else 'production'),
                '分流方式与 BOM 供货方式不符')
        require(row['quantity'] == Decimal(declaration['demands'][key]),
            'BOM 需求数量已变化，请刷新后核对', code='BOM_SOURCE_CHANGED', status=409)
    _, allocations, stocks, demands = inventory_plan(run, data['quantity'], read, scope=scope,
        selected={lines[key].pk for key in selected}, extras={lines[key].pk: row['extraStockQuantity'] for key, row in selected.items()},
        basis=basis)
    state = basis.state
    result, changed = [], False
    for key, line in lines.items():
        row = selected.get(key)
        assigned = allocations.get(line.pk, [])
        current = state.get(disposition_source(line), {})
        committed = current.get('committed', ZERO)
        stock = stocks.get(line.pk, ZERO)
        if assigned:
            result.append({'runLineId': line.pk, 'action': 'reserve', 'quantity': stock,
                'extraStockQuantity': ZERO, 'note': row['note'] if row else data['note'],
                '_stockAllocations': assigned, '_preservePurchase': True,
                '_preserveOutsource': bool(committed)})
            changed |= stock != current.get('reserved', ZERO)
        if not row:
            continue
        if row['action'] == 'production':
            result.append(row)
            changed = True
            continue
        demand = demands[line.pk]
        if scope == 'parts':
            remaining = max(ZERO, demand-stock)
            if row['action'] == 'reserve':
                require(not row['extraStockQuantity'] and not remaining, '材料尚未全部到位，请先完成采购入库',
                    code='MATERIAL_NOT_READY', status=409)
                changed = True
                continue
            extra = row['extraStockQuantity']
        else:
            remaining = max(ZERO, demand-stock-committed)
            extra = max(ZERO, row['extraStockQuantity']-current.get('extra', ZERO))
        if remaining + extra:
            require(row['requiredDate'], '请填写需求日期')
            result.append({**row, 'quantity': remaining+committed if scope == 'production' else remaining,
                'extraStockQuantity': extra+current.get('extra', ZERO) if scope == 'production' else extra,
                '_preserveReserve': bool(current.get('reserved', ZERO) and not assigned)})
            changed = True
    preserve = {(disposition_source(line), 'outsource') for line in lines.values()
        if state.get(disposition_source(line), {}).get('committed') and not any(
            str(row['runLineId']) == str(line.pk) and row['action'] == 'outsource' for row in result)}
    preserve.update((disposition_source(lines[str(row['runLineId'])]), 'reserve')
        for row in result if row.get('_preserveReserve'))
    preserve.update((disposition_source(lines[str(row['runLineId'])]), 'purchase')
        for row in result if row.get('_preservePurchase'))
    validate_effective_demand(run, lines, result, demands, preserve=preserve, states=state)
    require(changed and result, '所选物料已安排且内容未变化，无需重复制单', code='PREPARATION_UNCHANGED', status=409)
    if validated_basis is not None:
        validated_basis.update(dispositions=basis.dispositions, effective=basis.state,
                               production=(basis.produced, basis.production_extras))
    return result
