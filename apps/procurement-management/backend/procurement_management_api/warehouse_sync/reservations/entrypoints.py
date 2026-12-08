"""Entry adapters keep network outside the existing atomic business commands."""
from uuid import uuid5, NAMESPACE_URL
from decimal import Decimal
from django.db import transaction

from ...access.permissions import require_task_writer
from ...bom.models import BomRun
from ...bom.calculation_services import prepare_source
from ...shared.services import check_version, signature
from ...shared.serializers import wire
from ...shared.errors import require
from ..live_inventory import read_inventory, apply_inventory_read
from .coordinator import prepare_and_apply
from .models import WarehouseReservationCommand, WarehouseReservationOwner
from .guards import applying, with_source
from .plans import bom_payload, stock_payload


def command_key(ctx, run, data):
    return str(data.get('operationId') or uuid5(NAMESPACE_URL, signature({
        'run': str(run.pk), 'data': data, 'user': ctx.user_id})))


def confirm_bom(ctx, run, data):
    from ...bom.disposition_services import _confirm
    key = command_key(ctx, run, data)
    with applying(key):
        require_task_writer(ctx, run.task_product.task)
        previous = WarehouseReservationCommand.objects.filter(pk=key).first()
        if previous:
            payload, source = previous.payload, previous.operation_data['source']
        else:
            check_version(run, data['expectedVersion'])
            selected = [row['runLineId'] for row in data['items'] if row['action'] in ('reserve', 'transfer')]
            inventory_read = read_inventory(run.ledger_id, list(run.lines.filter(pk__in=selected).values_list('item_id', flat=True))) if selected else None
            if inventory_read:
                apply_inventory_read(inventory_read)
            source = prepare_source(ctx, {'taskProductId': str(run.task_product_id), 'splitKey': run.split_key,
                'expectedVersion': run.task_product.task.row_version})
            payload = bom_payload(ctx, run, data['items'], key, inventory_read=inventory_read)
            if not payload['owners']:
                return _confirm(ctx, run.pk, data, source)
        request = wire(data)
        def apply(command):
            rows = [{**row, **({'_stockAllocations': row['stockAllocations']} if row.get('stockAllocations') else {})}
                for row in data['items']]
            _confirm(ctx, run.pk, {**data, 'items': rows}, source)
            return {'runId': str(run.pk)}
        result = prepare_and_apply(ctx, run.task_product.task, payload, operation='bom-confirm',
            data={'request': request, 'source': wire(source)}, local_apply=apply)
    updated = BomRun.objects.get(pk=run.pk)
    updated.reservation_result = result
    return updated


def confirm_preparation(ctx, task, data, *, source_product=None):
    from ...tasks.flow_services import target_for, _execute
    from ...tasks.models import TaskFlowCommand
    key = str(data['operationId'])
    with applying(key):
        require_task_writer(ctx, task)
        previous = WarehouseReservationCommand.objects.filter(pk=key).first()
        if previous:
            payload, inventory_read, source = previous.payload, previous.operation_data.get('inventory'), previous.operation_data.get('source')
        else:
            if TaskFlowCommand.objects.filter(task=task, operation_id=key).exists():
                return _execute(ctx, task.pk, 'preparation', data, None)
            check_version(task, data['expectedVersion'])
            product, target = target_for(task, data, product=source_product)
            if data['action'] == 'stock':
                from .preview import preview_stock
                require(data.get('inventorySignature'), '请先读取实时库存并核对，再确认备料', code='LIVE_INVENTORY_REQUIRED', status=409)
                preview, binding, item, product, inventory_read = preview_stock(ctx, task, data)
                require(preview['inventorySignature'] == data['inventorySignature'],
                    '库存版本或选择范围已变化，请刷新后重新核对，草稿保留', code='WAREHOUSE_STOCK_CHANGED', status=409)
                require(data['quantity'] <= Decimal(preview['availableQuantity']),
                    '确认数量超过所选仓库的可分配量，请重新核对', code='STOCK_PLAN_EXCEEDED', status=409)
                apply_inventory_read(inventory_read)
                selected = {**data, 'warehouseIds': preview['warehouseIds']}
                payload, source = stock_payload(ctx, task, product, item, selected, binding=binding, positions=preview['positions']), None
            else:
                from ...tasks.parts_planning import prepare_read, confirmation_items
                run = BomRun.objects.filter(pk=data['runId'], task_product=product, split_key=data['splitKey']).defer('bom_source_snapshot').first()
                require(run, 'BOM 不属于当前产品', status=404)
                from ...tasks.outsourcing_planning import has_outsourcing
                inventory_read = prepare_read(ctx, task, data, target=(product, target), bom_run=run
                    ) if data['action'] == 'parts' or has_outsourcing(run) else None
                if (inventory_read and (data.get('prePurchase') or data.get('preOutsource'))
                        and not any(row['positions'] for row in inventory_read['rows'] if row.get('matched'))
                        and not WarehouseReservationOwner.objects.filter(
                            product=product, split_key=run.split_key, owner_key__startswith='bom:').exists()):
                    # With no physical positions or old owners there is no remote
                    # prepare/commit. Publish and validate the same read once,
                    # under business locks, instead of publishing twice.
                    from ..inventory_preparation import prepare_inventory_read
                    source = prepare_source(ctx, {'taskProductId': str(product.pk), 'splitKey': run.split_key,
                        'expectedVersion': task.row_version}, authorized=(product, task))
                    prepared = prepare_inventory_read(inventory_read)
                    with with_source(source):
                        return _execute(ctx, task.pk, 'preparation', data, inventory_read,
                                        local_inventory_preparation=prepared)
                if inventory_read:
                    apply_inventory_read(inventory_read)
                    # This only prepares the remote command. The business command
                    # recalculates under its ledger/task/item locks before saving.
                    items = confirmation_items(run, data, inventory_read, lock=False)
                else:
                    items = data['items']
                payload = bom_payload(ctx, run, items, key, inventory_read=inventory_read)
                source = prepare_source(ctx, {'taskProductId': str(product.pk), 'splitKey': data['splitKey'],
                    'expectedVersion': task.row_version})
                if not payload['owners']:
                    with with_source(source):
                        return _execute(ctx, task.pk, 'preparation', data, inventory_read)
        request = {'request': wire(data), 'inventory': wire(inventory_read), 'source': wire(source)}
        def apply(command):
            with with_source(source):
                return _execute(ctx, task.pk, 'preparation', data, inventory_read)
        return prepare_and_apply(ctx, task, payload, operation='task-preparation', data=request, local_apply=apply)
