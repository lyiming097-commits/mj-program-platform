"""Read-only allocation preview, tied to live stock versions and explicit scope."""
from decimal import Decimal
from ...shared.errors import require
from ...shared.services import signature, check_version
from ...access.permissions import require_task_writer
from ...tasks.flow_services import target_for
from ...tasks.flow_preparation import execution_item
from ...tasks.receipts import require_product_received
from ..live_inventory import read_inventory
from .bindings import read_binding


def preview_stock(ctx, task, data):
    require_task_writer(ctx, task)
    check_version(task, data['expectedVersion'])
    product, split = target_for(task, data)
    from ...access.reserve_scope import product_ids
    allowed = product_ids(ctx, task)
    require(allowed is None or product.pk in allowed, '产品不存在或无权访问', status=404)
    require_product_received(product)
    item = execution_item(split) if split else product.item
    require(item and item.enabled, '产品缺少有效物料关联', status=409)
    target = read_binding(task.ledger_id)
    bound = target['materials'].get(str(item.pk))
    require(bound and bound['unit'] == item.unit, '物料缺少稳定仓储绑定或单位不一致', code='WAREHOUSE_MATERIAL_UNBOUND', status=409)
    read = read_inventory(task.ledger_id, [item.pk])
    material = next(row for row in read['rows'] if row['code'] == item.code)
    require(str(material['materialId']) == str(bound['materialId']), '实时物料与稳定关联不一致', code='WAREHOUSE_MATERIAL_UNBOUND', status=409)
    positions = [position for position in material['positions'] if str(position['companyId']) == str(target['companyId'])
        and str(position['warehouseId']) in set(map(str, target['warehouseIds']))]
    requested = list(map(str, data.get('warehouseIds') or [row['warehouseId'] for row in positions]))
    require(requested and len(requested) == len(set(requested)) and set(requested) <= {row['warehouseId'] for row in positions},
        '请选择绑定范围内的有效库存仓库；无有效位置时不能确认备料', code='WAREHOUSE_SCOPE_INVALID', status=409)
    selected = [position for position in positions if position['warehouseId'] in requested]
    require(all(position.get('stockVersion') for position in selected), '仓储未返回库存版本，请刷新并核对接口版本', code='WAREHOUSE_INVALID_RESPONSE', status=502)
    digest = signature({'scope': target['scopeSignature'], 'task': str(task.pk), 'version': task.row_version,
        'product': str(product.pk), 'split': data.get('splitKey', ''), 'item': str(item.pk),
        'positions': sorted((row['warehouseId'], row['stockVersion'], row['availableQuantity']) for row in selected)})
    result = {'inventorySignature': digest, 'companyId': str(target['companyId']), 'checkedAt': read['checkedAt'],
        'warehouseIds': requested, 'positions': positions, 'unit': item.unit,
        'availableQuantity': format(sum((Decimal(row['availableQuantity']) for row in selected), Decimal(0)), '.6f')}
    return result, target, item, product, read
