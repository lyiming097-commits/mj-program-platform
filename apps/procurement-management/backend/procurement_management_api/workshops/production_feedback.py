"""Versioned cumulative warehouse facts, serialized by the procurement ledger."""
from types import SimpleNamespace
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from ..catalogs.models import Ledger
from ..shared.errors import require
from ..shared.services import touch
from ..warehouse.feedback import quantity
from ..warehouse.models import WarehouseFeedback
from ..warehouse_sync.handlers import inbox, remember
from .models import WarehouseCollaboration

ACTOR = SimpleNamespace(user_id='service:warehouse-management')


@transaction.atomic
def receive(message):
    payload = message.get('payload')
    require(isinstance(payload, dict), '生产回执格式无效')
    require(message.get('kind') in ('production_ack', 'production_fact') and message.get('key') == str(payload.get('taskId')), '生产回执身份无效')
    ledger = Ledger.objects.select_for_update(no_key=True).filter(pk=payload.get('ledgerId'), enabled=True).first()
    require(ledger is not None, '回执账套无效', status=409)
    row = WarehouseCollaboration.objects.select_for_update(of=('self',)).select_related('task__production_line', 'task__assembly_line__target__task_product').filter(task_id=payload.get('taskId'), ledger=ledger).first()
    require(row and row.company_id == str(payload.get('companyId')), '生产回执与已下推来源或公司不一致', status=409)
    replay = inbox(message)
    if replay:
        return {'result':replay}
    if message['kind'] == 'production_ack':
        require(payload.get('status') in ('ready','blocked'), '来源确认状态无效')
        row.sync_error = str(payload.get('error',''))[:2000]
        if row.status not in ('received','partial_receipt'):
            row.status = 'ready' if payload['status'] == 'ready' else 'blocked'
        row.warehouse_snapshot = {**row.warehouse_snapshot, 'source':payload}
        remember(message, ledger.pk, 'workshop_task', row.task_id)
    else:
        split_key = row.task.assembly_line.target.split_key if row.task.assembly_line_id else ''
        require(payload.get('splitKey', '') == split_key, '生产回执与装配执行项不一致', status=409)
        registered, received, posted = (quantity(payload, k) for k in ('registeredQuantity','receivedQuantity','postedQuantity'))
        from .receipt_progress import receipt_limit
        require(posted <= received <= registered <= receipt_limit(row), '仓储数量超过生产来源收货额度或累计数量不一致', status=409)
        stamp = parse_datetime(str(payload.get('asOf','')))
        require(stamp and timezone.is_aware(stamp), '生产回执时间须包含时区')
        previous = row.warehouse_snapshot.get('facts',{})
        require(not previous or stamp >= parse_datetime(previous['asOf']), '生产回执时间倒退', status=409)
        task = row.task
        # Make this source's cumulative fact visible before aggregation syncs timing.
        row.warehouse_snapshot = {**row.warehouse_snapshot, 'facts':payload}
        row.save(update_fields=['warehouse_snapshot'])
        if task.production_line_id:
            line = task.production_line
            remember(message, ledger.pk, 'production_line', line.pk)
            current = WarehouseFeedback.objects.filter(production_line=line, is_current=True).first()
            WarehouseFeedback.objects.filter(production_line=line, is_current=True).update(is_current=False)
            row.receipt = WarehouseFeedback.objects.create(ledger=ledger, production_line=line, kind='production_receipt',
                source_app='warehouse-management', external_id=str(task.pk), source_revision=current.source_revision+1 if current else 1,
                received_quantity=received, qualified_quantity=posted, inspection_required=False,
                status='completed' if posted >= row.quantity else 'partial' if received else 'pending', as_of=stamp,
                source_snapshot=payload, created_by_user_id=ACTOR.user_id)
            if task.external_batch_id:
                from decimal import Decimal
                siblings=WarehouseCollaboration.objects.filter(task__production_line=line,task__external_batch_id__isnull=False)
                total_received=sum((Decimal(x.warehouse_snapshot.get('facts',{}).get('receivedQuantity','0')) for x in siblings),Decimal(0))
                total_posted=sum((Decimal(x.warehouse_snapshot.get('facts',{}).get('postedQuantity','0')) for x in siblings),Decimal(0))
                require(total_posted <= line.quantity,'分批合格入库超过生产需求',status=409)
                row.receipt.received_quantity=total_received;row.receipt.qualified_quantity=total_posted;row.receipt.save()
                line.qualified_quantity=total_posted
            else:
                line.qualified_quantity = posted
            touch(line, ACTOR)
        else:
            product = task.assembly_line.target.task_product
            remember(message, ledger.pk, 'assembly_product', product.pk)
            from ..warehouse.finished_inbounds.projection import aggregate
            row.receipt = aggregate(product)
        row.status = 'received' if posted >= row.quantity else 'partial_receipt' if received else 'ready'
        from ..tasks.flow_timing_events import sync_warehouse
        sync_warehouse(ACTOR, row.receipt)
    touch(row, ACTOR)
    from .task_services import invalidate
    invalidate(ACTOR, row.task)
    return {'result':'applied'}
