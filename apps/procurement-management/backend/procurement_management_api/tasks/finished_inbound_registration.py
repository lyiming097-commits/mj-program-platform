"""Register finished goods awaiting warehouse receipt, without reserving stock."""
from ..shared.errors import require


STOCK_PURPOSE = 'finished-inbound'


def register(ctx, task, data, *, options):
    # Keep the historical stock registration shape for its existing warehouse
    # dispatch/receipt contract. The command and purpose distinguish new receipts
    # from calls that must reserve goods already present in a warehouse.
    require(data['action'] == 'stock', '成品入库入口仅支持待入库成品登记')
    require(task.ledger.enabled, '当前账套已停用', status=409)
    from .flow_services import prepare, target_for
    from .flow_preparation import execution_item
    product, target = target_for(task, data)
    item = execution_item(target) if target else product.item
    require(item and item.enabled, '请先匹配有效的采购产品档案')
    from ..shared.serializers import wire
    from ..warehouse.finished_inbounds.services import request_dispatch
    saved = prepare(ctx, task, {**data, 'completed': False}, stock_purpose=STOCK_PURPOSE)
    dispatch = request_dispatch(ctx, task.pk, saved['id'], wire({
        'operationId': data['operationId'], 'expectedVersion': task.row_version,
        'registrationVersion': saved['version'], 'warehouseId': data['warehouseId'],
        'unitCost': data['unitCost'], 'zeroCostConfirmed': data['zeroCostConfirmed'],
        'note': data['note'],
    }), options=options)
    return {**saved, 'warehouseDispatch': dispatch}
