"""Authorize once, freeze a snapshot, and enqueue without remote IO under locks."""
from decimal import Decimal, InvalidOperation
from uuid import UUID
from django.db import transaction
from ...access.permissions import visible_tasks, require_task_writer
from ...catalogs.models import Ledger
from ...shared.errors import DomainError, require
from ...shared.services import signature, check_version, touch
from ...tasks.models import ProcurementTask, TaskPreparationRegistration, TaskArchive
from ...tasks.receipts import require_product_received
from ...warehouse_sync.reservations.stock_identity import registration_keys
from ...warehouse_sync.reservations.models import WarehouseReservationOwner
from ...audit.services import log
from .models import FinishedInboundDispatch
from .client import FinishedInboundClient

ACTIVE = ('queued', 'running', 'retry_wait')


def creation_options(ctx, task_id):
    task = visible_tasks(ctx).select_related('ledger').filter(pk=task_id).first()
    require(task, '对象不存在或无权访问', status=404)
    require_task_writer(ctx, task)
    from ...tasks.execution_modes import require_product_flow
    require_product_flow(task)
    require(task.ledger.enabled, '当前账套已停用', status=409)
    require(task.received_at and task.status in ('received', 'running', 'partially_received'),
            '任务尚未接收或已结束', status=409)
    require(not TaskArchive.objects.filter(task=task, status='completed').exists(), '已归档任务不可下推', status=409)
    return FinishedInboundClient().options(task.ledger_id)


def registration_for(ctx, task_id, registration_id):
    from ...access.reserve_scope import products
    from ...tasks.models import TaskProduct
    visible_products = products(ctx, TaskProduct.objects.filter(task_id=task_id))
    row = TaskPreparationRegistration.objects.select_related('task', 'task_product__item', 'ledger').filter(
        pk=registration_id, task_id=task_id, task_product__in=visible_products).first()
    require(row, '登记不属于当前任务', status=404)
    return row


def eligibility(ctx, row):
    require_task_writer(ctx, row.task)
    from ...tasks.execution_modes import require_product_flow
    require_product_flow(row.task_product)
    require(row.action == 'stock', '此登记不支持生成成品入库单')
    require(not WarehouseReservationOwner.objects.filter(task=row.task,
        owner_key=registration_keys([row])[row.pk]).exists(), '库存预留不支持生成成品入库单')
    require(row.ledger.enabled, '当前账套已停用', status=409)
    require(row.task.status in ('received', 'running', 'partially_received'), '任务尚未接收或已结束', status=409)
    require(not TaskArchive.objects.filter(task=row.task, status='completed').exists(), '已归档任务不可下推', status=409)
    require_product_received(row.task_product)
    product = row.task_product
    target = product.assembly_targets.filter(split_key=row.split_key).first() if row.split_key else None
    from ...workshops.models import WarehouseCollaboration
    published = WarehouseCollaboration.objects.filter(task__assembly_line__target__task_product=product,
        task__assembly_line__target__split_key=row.split_key)
    used = sum((x.quantity for x in published), Decimal(0))
    from .allocations import allocated_quantity
    used += allocated_quantity(product, row.split_key, exclude_registration=row)
    require(used + row.quantity <= (target.required_quantity if target else product.quantity),
        '产品额度已由车间生产来源或其他成品入库登记占用，请核对原单据', code='ASSEMBLY_QUOTA_EXCEEDED', status=409)
    from ...tasks.flow_preparation import execution_item
    item = execution_item(target) if target else product.item
    require(item and item.enabled, '请先匹配有效的采购产品档案')
    require(item.code.strip(), '产品缺少有效金蝶编码，无法生成仓储成品入库单', code='WAREHOUSE_ITEM_CODE_REQUIRED', status=409)
    require(item.code == (target.item_code if target else product.item_code)
            and item.unit == (target.unit if target else product.unit), '产品档案编码或单位与登记不一致', status=409)
    # Historical unassociated receipts must never be turned into another physical receipt.
    receipts = product.warehouse_feedbacks.filter(kind='finished_receipt', is_current=True, qualified_quantity__gt=0)
    if receipts.exists():
        from ...warehouse_sync.models import WarehouseExternalFact
        facts = WarehouseExternalFact.objects.filter(target_kind='assembly_product', target_id=product.pk)
        require(facts.filter(kind='finished_inbound').exists() and not facts.filter(kind='receipt').exists(),
                '该产品已有入库事实但未明确归属此登记，请先核对，避免重复入库', code='HISTORICAL_RECEIPT_UNBOUND', status=409)
    return item


def representation(row):
    return {'id': str(row.pk), 'registrationId': str(row.source_id), 'status': row.status,
        'error': row.error, 'operationId': str(row.operation_id), 'payload': {
            key: row.payload.get(key) for key in ('warehouseId', 'companyId', 'companyName', 'warehouseName', 'unitCost', 'zeroCostConfirmed')},
        'inputNote': row.payload.get('inputNote', ''), 'warehouse': row.result, 'version': str(row.row_version)}


def read(ctx, task_id, registration_id, client=None):
    row = registration_for(ctx, task_id, registration_id)
    dispatch = FinishedInboundDispatch.objects.filter(registration=row).first()
    result = {'registrationVersion': str(row.row_version), 'taskVersion': str(row.task.row_version),
        'dispatch': representation(dispatch) if dispatch else None, 'options': None, 'disabledReason': ''}
    if dispatch and dispatch.status != 'failed':
        return result
    try:
        eligibility(ctx, row)
        result['options'] = (client or FinishedInboundClient()).options(row.ledger_id)
    except DomainError as exc:
        if not dispatch:
            raise
        result['disabledReason'] = str(exc)
    return result


def validate_input(data):
    require(isinstance(data, dict), '下推内容无效')
    try:
        operation = UUID(str(data.get('operationId')))
        raw = data.get('unitCost')
        require(isinstance(raw, str) and raw.strip(), '请填写库存单位成本')
        cost = Decimal(raw)
        require(cost.is_finite() and 0 <= cost < Decimal('10000000000000000')
                and cost == cost.quantize(Decimal('.000001')), '库存单位成本须为非负数，最多六位小数')
    except (ValueError, TypeError, InvalidOperation):
        require(False, '操作 ID 或库存单位成本无效')
    require(cost != 0 or data.get('zeroCostConfirmed') is True, '零成本登记需要明确确认', code='ZERO_COST_CONFIRMATION_REQUIRED')
    require(isinstance(data.get('warehouseId'), str) and data['warehouseId'].isdigit(), '请选择目标仓库')
    require(isinstance(data.get('note', ''), str) and len(data.get('note', '')) <= 10000, '备注过长或格式无效')
    return operation


def request_dispatch(ctx, task_id, registration_id, data, client=None, *, options=None):
    operation = validate_input(data)
    row = registration_for(ctx, task_id, registration_id)
    digest = signature({'data': data, 'userId': ctx.user_id, 'actorUserId': ctx.actor_user_id})
    # Preserve original commands across stale browser versions and network failures.
    previous = FinishedInboundDispatch.objects.filter(registration=row).first()
    if previous and (previous.operation_id == operation or previous.status != 'failed'):
        require_task_writer(ctx, row.task)
        require(previous.operation_id == operation and previous.request_signature == digest,
                '该登记已有下推请求，请核对原请求结果', code='IDEMPOTENCY_CONFLICT', status=409)
        return representation(previous)
    eligibility(ctx, row)
    if options is None:
        options = (client or FinishedInboundClient()).options(row.ledger_id)
    require(any(str(wh['id']) == data['warehouseId'] for wh in options['warehouses']), '所选仓库不在允许范围', status=409)
    return _enqueue(ctx, task_id, registration_id, data, operation, digest, options)


@transaction.atomic
def _enqueue(ctx, task_id, registration_id, data, operation, digest, options):
    row = registration_for(ctx, task_id, registration_id)
    Ledger.objects.select_for_update(no_key=True).get(pk=row.ledger_id)
    task = ProcurementTask.objects.select_for_update(no_key=True).get(pk=task_id)
    row = TaskPreparationRegistration.objects.select_for_update(of=('self',)).select_related('task_product__item', 'ledger').get(pk=registration_id)
    row.task = task
    previous = FinishedInboundDispatch.objects.select_for_update().filter(registration=row).first()
    if previous and (previous.operation_id == operation or previous.status != 'failed'):
        require(previous.operation_id == operation and previous.request_signature == digest,
                '此登记已有其他下推请求', code='IDEMPOTENCY_CONFLICT', status=409)
        return representation(previous)
    require(not FinishedInboundDispatch.objects.exclude(registration=row).filter(operation_id=operation).exists(), '操作 ID 已被使用', code='IDEMPOTENCY_CONFLICT', status=409)
    check_version(task, data.get('expectedVersion'))
    check_version(row, data.get('registrationVersion'))
    item = eligibility(ctx, row)
    def name(user_id):
        return next((person.get('rawName') or person.get('name') or user_id for person in ctx.employees if person['userId'] == user_id), user_id)
    handler = ctx.employee(row.handler_user_id)
    handler_name = handler.get('rawName') or handler.get('name') or row.handler_user_id
    note = f'采购任务：{task.number}\n产品：{item.name}（{item.code}）\n登记数量：{row.quantity} {item.unit}\n登记日期：{row.registered_date}\n经办人：{handler_name}'
    if data.get('note', '').strip():
        note += '\n备注：' + data['note'].strip()
    payload = {'taskVersion': str(task.row_version), 'registrationVersion': str(row.row_version), 'registrationId': str(row.pk), 'taskId': str(task.pk), 'taskNumber': task.number,
        'productId': str(row.task_product_id), 'splitKey': row.split_key, 'ledgerId': str(row.ledger_id),
        'companyId': str(options['companyId']), 'companyName': options['companyName'], 'warehouseId': data['warehouseId'],
        'warehouseName': next(wh['name'] for wh in options['warehouses'] if str(wh['id']) == data['warehouseId']),
        'quantity': str(row.quantity), 'registeredDate': str(row.registered_date), 'unitCost': data['unitCost'],
        'zeroCostConfirmed': data.get('zeroCostConfirmed') is True, 'handlerUserId': row.handler_user_id,
        'handlerName': handler_name, 'note': note, 'inputNote': data.get('note', ''),
        'item': {'itemId': str(item.pk), 'code': item.code, 'name': item.name, 'unit': item.unit, 'specification': item.model},
        'operator': {'userId': ctx.user_id, 'name': name(ctx.user_id), 'actorUserId': ctx.actor_user_id, 'actorName': name(ctx.actor_user_id)}}
    if previous:
        previous.operation_id, previous.request_signature, previous.payload = operation, digest, payload
        previous.status, previous.error, previous.next_attempt_at = 'queued', '', None
        previous.lease_until, previous.lease_token = None, ''
        previous.save()
        dispatch = previous
    else:
        dispatch = FinishedInboundDispatch.objects.create(ledger=row.ledger, task=task, registration=row,
            operation_id=operation, request_signature=digest, payload=payload, created_by_user_id=ctx.user_id)
    touch(task, ctx)
    log(ctx, dispatch, 'finished_inbound_dispatch', {'registrationId': str(row.pk)})
    return representation(dispatch)
