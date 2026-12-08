"""Recover a missing inbound intent without recording historical output again."""
from decimal import Decimal, InvalidOperation

from ..shared.errors import require
from ..shared.serializers import wire
from ..tasks.models import TaskNodeRecord
from ..tasks.mutation_guards import require_mutable
from .completion_inbounds import enqueue
from .models import AssemblyTarget


def batch_quantity(metadata):
    try:
        quantity = Decimal(str(metadata.get('newlyCompletedQuantity',
            Decimal(str(metadata['completedQuantity'])) - Decimal(str(metadata['previousQuantity'])))))
        return quantity if quantity.is_finite() and quantity > 0 else Decimal(0)
    except (KeyError, TypeError, ValueError, InvalidOperation):
        return Decimal(0)


def pending(task):
    result = {}
    rows = TaskNodeRecord.objects.filter(task=task, node_id='assembly',
        kind='assembly-manual-completion', assembly_inbound_dispatch__isnull=True).order_by('created_at', 'pk')
    for row in rows:
        metadata = row.result_object
        quantity = batch_quantity(metadata)
        if not quantity or not metadata.get('targetId'):
            continue
        result.setdefault(metadata['targetId'], []).append(wire({
            'recordId': row.pk, 'productId': metadata.get('productId'),
            'splitKey': metadata.get('splitKey', ''), 'quantity': quantity,
            'completedDate': metadata.get('completedDate'), 'workerName': metadata.get('workerName'),
        }))
    return result


def recover(ctx, task, data, *, warehouse_options):
    # The normal task command owns authorization, product receipt, locks and replay.
    require_mutable(task=task)
    require(data['confirmed'], '请确认该批实物已装配完成且尚未另行办理入库')
    node = TaskNodeRecord.objects.filter(pk=data['recordId'], task=task, node_id='assembly',
        kind='assembly-manual-completion', result_object__productId=str(data['productId']),
        result_object__splitKey=data['splitKey']).first()
    require(node, '历史装配完成记录不属于当前产品', status=404)
    require(not hasattr(node, 'assembly_inbound_dispatch'),
        '该完成记录已有下推请求，请核对原入库单或重试原请求', status=409)
    metadata = node.result_object
    target = AssemblyTarget.objects.filter(pk=metadata.get('targetId'),
        task_product__task=task, task_product_id=data['productId'], split_key=data['splitKey']).first()
    require(target, '历史装配执行项不存在', status=404)
    quantity = batch_quantity(metadata)
    require(quantity > 0, '历史完成数量不完整，请先核对原记录', status=409)
    require(Decimal(str(metadata['completedQuantity'])) <= target.manual_completed_quantity,
        '历史完成量已调整，请先核对有效装配完成量', status=409)
    require(metadata.get('completedDate') and metadata.get('workerUserId'),
        '历史完成日期或确认人缺失，请先核对原记录', status=409)
    frozen = {**data, 'completedDate': metadata['completedDate'],
        'workerUserId': metadata['workerUserId'], 'note': metadata.get('note', node.note)}
    inbound = enqueue(ctx, task, target, node, frozen, quantity=quantity, warehouse_options=warehouse_options)
    return {'recordId': str(node.pk), 'inbound': inbound}
