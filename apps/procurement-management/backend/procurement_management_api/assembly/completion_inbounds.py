"""Publish actual manual output as source-backed warehouse production inbounds."""
from decimal import Decimal
from django.db import transaction

from ..access.permissions import visible_tasks
from ..audit.services import log
from ..catalogs.models import Ledger
from ..shared.errors import require
from ..shared.serializers import wire
from ..shared.services import check_version, signature, touch
from ..tasks.models import ProcurementTask, TaskArchive
from ..warehouse.finished_inbounds.allocations import allocated_quantity
from ..warehouse.finished_inbounds.client import FinishedInboundClient
from ..warehouse.finished_inbounds.models import FinishedInboundDispatch
from ..warehouse.finished_inbounds.services import representation, validate_input
from ..workshops.models import WarehouseCollaboration


def require_editor(ctx, task):
    from ..tasks.execution_detail import _capabilities
    require(_capabilities(ctx, task, 'assembly')['canEdit'], '无权办理装配', status=403)
    require(task.ledger.enabled, '当前账套已停用', status=409)
    require(task.received_at and task.status in ('received', 'running', 'partially_received'),
            '任务尚未接收或已结束', status=409)
    require(not TaskArchive.objects.filter(task=task, status='completed').exists(), '已归档任务不可修改', status=403)


def options(ctx, task_id):
    task = visible_tasks(ctx).select_related('ledger').filter(pk=task_id).first()
    require(task, '对象不存在或无权访问', status=404)
    require_editor(ctx, task)
    return FinishedInboundClient().options(task.ledger_id)


def enqueue(ctx, task, target, node, data, *, quantity, warehouse_options):
    """Caller holds the ledger/task lock and commits completion + intent together."""
    validate_input(wire(data))
    require(warehouse_options is not None, '请重新加载目标仓库后提交', status=409)
    warehouse = next((row for row in warehouse_options['warehouses']
                      if str(row['id']) == data['warehouseId']), None)
    require(warehouse, '所选仓库不在当前账套允许范围', status=409)
    from ..tasks.flow_preparation import execution_item
    item = execution_item(target)
    require(item and item.enabled and item.code == target.item_code and item.unit == target.unit,
            '产品尚未匹配有效采购物料档案，请先核对编码和单位', code='SOURCE_ITEM_REQUIRED', status=409)
    publications = WarehouseCollaboration.objects.filter(task__assembly_line__target=target)
    used = sum((row.quantity for row in publications), Decimal(0))
    used += allocated_quantity(target.task_product, target.split_key)
    require(used + quantity <= target.required_quantity,
            '该产品已有仓储来源或成品入库单占用额度，请核对已有单据，避免重复入库',
            code='ASSEMBLY_QUOTA_EXCEEDED', status=409)
    # Unassociated historical receipts cannot safely be issued a second time.
    receipts = target.task_product.warehouse_feedbacks.filter(kind='finished_receipt', is_current=True,
                                                            received_quantity__gt=0)
    if receipts.exists():
        from ..warehouse_sync.models import WarehouseExternalFact
        facts = WarehouseExternalFact.objects.filter(target_kind='assembly_product', target_id=target.task_product_id)
        require(facts.filter(kind__in=('finished_inbound', 'production_fact')).exists()
                and not facts.filter(kind='receipt').exists(),
                '产品已有未明确归属的历史入库记录，请核对原单据，避免重复入库',
                code='HISTORICAL_RECEIPT_UNBOUND', status=409)
    worker = ctx.employee(data['workerUserId'])
    worker_name = worker.get('rawName') or worker.get('name') or data['workerUserId']
    def name(user_id):
        return next((row.get('rawName') or row.get('name') or user_id
                     for row in ctx.employees if row['userId'] == user_id), user_id)
    payload = wire({'taskVersion': task.row_version, 'registrationVersion': node.row_version,
        'registrationId': node.pk, 'taskId': task.pk, 'taskNumber': task.number,
        'productId': target.task_product_id, 'splitKey': target.split_key, 'ledgerId': task.ledger_id,
        'companyId': str(warehouse_options['companyId']), 'companyName': warehouse_options['companyName'],
        'warehouseId': data['warehouseId'], 'warehouseName': warehouse['name'], 'quantity': quantity,
        'registeredDate': data['completedDate'], 'unitCost': data['unitCost'],
        'zeroCostConfirmed': data['zeroCostConfirmed'], 'handlerUserId': data['workerUserId'],
        'handlerName': worker_name, 'inputNote': data['note'],
        'note': f'采购任务：{task.number}\n人工装配完成：{quantity} {target.unit}\n确认人：{worker_name}\n{data["note"]}',
        'item': {'itemId': item.pk, 'code': item.code, 'name': item.name, 'unit': item.unit, 'specification': item.model},
        'operator': {'userId': ctx.user_id, 'name': name(ctx.user_id),
                     'actorUserId': ctx.actor_user_id, 'actorName': name(ctx.actor_user_id)}})
    row = FinishedInboundDispatch.objects.create(ledger=task.ledger, task=task,
        assembly_completion=node, assembly_target=target, operation_id=node.pk,
        request_signature=signature(payload), payload=payload, created_by_user_id=ctx.user_id)
    log(ctx, row, 'assembly_completion_inbound', {'recordId': str(node.pk), 'quantity': str(quantity)})
    return representation(row)


def projection(task):
    result = {}
    for row in FinishedInboundDispatch.objects.filter(task=task, assembly_completion__isnull=False).order_by('created_at'):
        result.setdefault(row.assembly_target_id, []).append({**representation(row),
            'quantity': row.payload['quantity'], 'completedDate': row.payload['registeredDate']})
    return result


@transaction.atomic
def retry(ctx, task_id, record_id, data):
    task = visible_tasks(ctx).select_related('ledger').filter(pk=task_id).first()
    require(task, '对象不存在或无权访问', status=404)
    Ledger.objects.select_for_update().get(pk=task.ledger_id)
    task = ProcurementTask.objects.select_for_update().get(pk=task_id)
    require_editor(ctx, task)
    row = FinishedInboundDispatch.objects.select_for_update().filter(task=task, assembly_completion_id=record_id).first()
    require(row, '装配完成下推记录不存在', status=404)
    legacy = (row.status == 'succeeded' and not row.result.get('productionTaskId'))
    if row.status != 'failed' and not legacy:
        return representation(row)
    check_version(row, data['expectedVersion'])
    row.status, row.error, row.next_attempt_at = 'queued', '', None
    row.lease_until, row.lease_token = None, ''
    touch(row, ctx)
    touch(task, ctx)
    log(ctx, row, 'repair_assembly_completion_inbound' if legacy else 'retry_assembly_completion_inbound')
    return representation(row)
