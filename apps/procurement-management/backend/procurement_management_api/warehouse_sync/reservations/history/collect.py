"""Read existing plan identities; never infer physical issues from manual flags."""
from decimal import Decimal
from ....inventory.models import InventoryReservation, InventoryTransferRequest
from ....tasks.models import TaskPreparationRegistration
from ..stock_identity import registration_keys
from ....catalogs.models import Item
from ....shared.services import signature


def collect(ledger_ids):
    plans, conflicts = [], []
    def conflict(plan, code, message):
        conflicts.append({**{key: plan.get(key, '') for key in ('ledgerId', 'taskId', 'taskNumber', 'sourceKind', 'recordId', 'ownerKey')},
            'code': code, 'message': message})

    registrations = [row for row in TaskPreparationRegistration.objects.filter(ledger_id__in=ledger_ids, action='stock')
                     .select_related('task', 'task_product__item').order_by('pk')
                     if row.details.get('stockPurpose') != 'finished-inbound']
    keys = registration_keys(registrations)
    for row in registrations:
        key = keys[row.pk]
        product = row.task_product
        target = product.assembly_targets.filter(split_key=row.split_key).first() if row.split_key else None
        item = Item.objects.filter(code=target.item_code, unit=target.unit, enabled=True).first() if target else product.item
        plan = {'sourceKind': 'stock', 'recordId': str(row.pk), 'ownerKey': key,
            'ledgerId': str(row.ledger_id), 'taskId': str(row.task_id), 'taskNumber': row.task.number,
            'taskVersion': str(row.task.row_version), 'productId': str(product.pk), 'splitKey': row.split_key,
            'sourceSignature': signature({'registration': str(row.pk), 'version': row.row_version, 'taskVersion': row.task.row_version}),
            'itemId': str(item.pk) if item else '', 'unit': target.unit if target else product.unit,
            'quantity': format(row.quantity, '.6f'), 'allocations': [], 'version': '0'}
        if product.ledger_id != row.ledger_id or row.task.ledger_id != row.ledger_id or target is None and row.split_key:
            conflict(plan, 'SOURCE_MISMATCH', '历史产品、拆单或账套关联不一致')
        if row.details.get('completed'):
            conflict(plan, 'FULFILLMENT_AMBIGUOUS', '手工完成标记不能证明实际领用，请核对真实出库依据')
        if row.task.status not in ('received', 'running', 'partially_received'):
            conflict(plan, 'SOURCE_INACTIVE', '历史库存调用所属任务未生效或已经结束，请核对是否仍需占用')
        if not item or not item.enabled:
            conflict(plan, 'WAREHOUSE_MATERIAL_UNBOUND', '产品或拆单缺少有效稳定物料关联')
        plans.append(plan)

    groups = {}
    for model, relation in ((InventoryReservation, 'inventory_snapshot'), (InventoryTransferRequest, 'source_snapshot')):
        query = model.objects.filter(disposition__ledger_id__in=ledger_ids, status='planned', warehouse_reservation__isnull=True).select_related(
            'disposition__bom_run_line__run__task_product__task', 'warehouse_fact', relation)
        for row in query.order_by('pk'):
            disposition, stock = row.disposition, row.warehouse_fact or getattr(row, relation)
            line, key = disposition.bom_run_line, 'bom:' + disposition.source_key
            run, product = line.run, line.run.task_product
            task = product.task
            group_key = (str(disposition.ledger_id), key)
            plan = groups.setdefault(group_key, {'sourceKind': 'bom', 'recordId': str(disposition.pk), 'planIds': [], 'ownerKey': key,
                'ledgerId': str(disposition.ledger_id), 'taskId': str(task.pk), 'taskNumber': task.number,
                'taskVersion': str(task.row_version), 'productId': str(product.pk), 'splitKey': run.split_key,
                'sourceSignature': signature({'run': str(run.pk), 'source': run.source_signature, 'version': run.row_version}),
                'itemId': str(line.item_id) if line.item_id else '', 'unit': line.unit, 'quantity': '0.000000', 'allocations': [], 'version': '0'})
            plan['planIds'].append({'kind': 'transfer' if model is InventoryTransferRequest else 'reserve', 'id': str(row.pk)})
            plan['quantity'] = format(Decimal(plan['quantity']) + row.quantity, '.6f')
            if not stock or stock.item_id != line.item_id:
                conflict(plan, 'SNAPSHOT_UNRESOLVED', f'计划 {row.pk} 没有一致的库存来源或物料关联')
                continue
            plan['allocations'].append({'warehouseId': str(stock.warehouse_external_id),
                'sourceLedgerId': str(row.ledger_id) if model is InventoryTransferRequest else str(disposition.ledger_id),
                'companyId': str(getattr(stock, 'company_external_id', '')), 'quantity': format(row.quantity, '.6f')})
            if model is InventoryTransferRequest:
                conflict(plan, 'TRANSFER_DESTINATION_REQUIRED', f'调拨计划 {row.pk} 未保存明确的目标仓库和库位，须管理员逐项核对')
            if task.status not in ('received', 'running', 'partially_received') or not run.confirmed_at:
                conflict(plan, 'SOURCE_INACTIVE', '库存计划的任务或 BOM 确认状态无效，请核对是否仍需占用')
    plans.extend(groups.values())
    from ..models import WarehouseReservationOwner
    linked = {(str(ledger), key) for ledger, key in WarehouseReservationOwner.objects.filter(ledger_id__in=ledger_ids).exclude(remote_id='').values_list('ledger_id', 'owner_key')}
    plans = [plan for plan in plans if (plan['ledgerId'], plan['ownerKey']) not in linked]
    identities = {(plan['ledgerId'], plan['ownerKey']) for plan in plans}
    return plans, [row for row in conflicts if (row['ledgerId'], row['ownerKey']) in identities]
