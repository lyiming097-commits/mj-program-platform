"""Read one's replaceable allocation, never add somebody else's hold to free stock."""
from decimal import Decimal

from ...shared.errors import require
from .client import ReservationClient
from .guards import current_command
from .models import WarehouseReservationOwner, WarehouseReservationCommand


def attach_credits(read, product, split_key, *, preserve_executed=False):
    read['reservationCredits'] = []
    read['executedOwnerKeys'] = []
    owners = list(WarehouseReservationOwner.objects.filter(product=product, split_key=split_key,
        owner_key__startswith='bom:').exclude(remote_id=''))
    if not owners:
        return read
    companies = {str(row.facts.get('companyId', '')) for row in owners}
    require(len(companies) == 1 and '' not in companies, '原预留公司范围不完整，请核对', code='RESERVATION_FACT_MISMATCH', status=409)
    facts = {str(row['id']): row for row in ReservationClient().facts(product.ledger_id, companies.pop(), taskId=str(product.task_id))}
    for owner in owners:
        fact = facts.get(owner.remote_id)
        require(fact and fact.get('ownerKey') == owner.owner_key and str(fact.get('version')) == str(owner.remote_version)
            and str(fact.get('productId')) == str(product.pk) and str(fact.get('taskId')) == str(product.task_id)
            and fact.get('splitKey', '') == split_key, '原预留版本或任务关联已变化，请刷新核对', code='RESERVATION_FACT_MISMATCH', status=409)
        require(not fact.get('frozenByCommandId') and fact.get('status') != 'prepared', '原预留正在处理，不能重算', code='WAREHOUSE_RESERVATION_BUSY', status=409)
        # Consumed quantities cannot be treated as reusable physical stock. The
        # warehouse supports residual replacement, but this BOM form must not
        # silently recalculate an already executed commercial purchase plan.
        executed = Decimal(fact.get('consumedQuantity', '0')) > 0 or Decimal(fact.get('inTransitQuantity', '0')) > 0
        require(preserve_executed or not executed,
            '该 BOM 已实际领用或存在在途调拨，请先在原执行单据核对剩余需求', code='EXECUTION_LOCKED', status=409)
        if executed:
            read['executedOwnerKeys'].append(owner.owner_key)
        read['reservationCredits'].append(fact)
    return read


def held_for(read, owner_keys, stock):
    return sum((Decimal(entry['heldQuantity']) for fact in read.get('reservationCredits', [])
        if fact['ownerKey'] in owner_keys and fact['status'] == 'active' and not fact.get('cancelRequested')
        for entry in fact.get('allocations', []) if str(entry['warehouseId']) == stock.warehouse_external_id
        and str(entry['companyId']) == stock.company_external_id and str(entry['materialId']) == stock.material_external_id), Decimal(0)) if stock.allocatable else Decimal(0)


def prepared_quantity(disposition, stock):
    """A local trace may only describe a plan already accepted by the warehouse."""
    key = current_command()
    require(key, '库存使用必须先由仓储准备预留，不能只保存本地计划', code='RESERVATION_REQUIRED', status=409)
    command = WarehouseReservationCommand.objects.filter(pk=key, task_id=disposition.bom_run_line.run.task_product.task_id,
        status='prepared').first()
    require(command is not None, '仓储准备尚未完成，不能写入库存计划', code='RESERVATION_STATE_CONFLICT', status=409)
    return sum((Decimal(item['quantity']) for owner in command.payload.get('owners', [])
        if owner['ownerKey'] == 'bom:' + disposition.source_key for item in owner['items']
        if str(item['materialId']) == stock.material_external_id
        and stock.warehouse_external_id in item['warehouseIds']), Decimal(0))
