from .material_policy import policy_transaction
"""Atomic, repeatable consumption of purchase intentions into commercial orders."""
from collections import OrderedDict
import hashlib
from decimal import Decimal
from django.db import transaction, connection
from ..access.permissions import require_task_writer, require_purchase_writer
from ..catalogs.models import Ledger
from ..tasks.models import ProcurementTask
from ..shared.errors import require
from ..shared.services import check_version, signature, touch
from ..shared.serializers import wire, record
from ..audit.services import log
from .models import PurchaseOrder, PurchaseAllocation
from .prepurchase_models import PrePurchase, PurchaseMakingCommand
from ..supplier_relations.supply_validation import require_supplied_items

ZERO = Decimal(0)


def remaining(row):
    return row.task_quantity + row.extra_quantity - row.ordered_task_quantity - row.ordered_extra_quantity


def require_supplier_materials(profile, rows, data, *, lock=False):
    """Ensure every selected source item is covered by the chosen shared supply relation."""
    items = []
    for value in data['items']:
        row = rows[value['prePurchaseId']]
        snap = row.item_snapshot
        items.append({'prePurchaseId': str(row.pk), 'itemId': row.item_id,
                      'itemCode': snap.get('item_code', ''), 'itemName': snap.get('item_name', ''),
                      'unit': snap.get('unit', '')})
    require_supplied_items(profile, items, kind=data.get('kind', 'purchase'), lock=lock)


def require_source(ctx, row, *, authorize=True, for_making=True):
    from ..access.reserve_scope import balances
    require(balances(ctx, PrePurchase.objects.filter(pk=row.pk)).exists(),
            '预采购不存在或无权访问', code='NOT_FOUND', status=404)
    if authorize:
        require_task_writer(ctx, row.task)
    require(row.status == 'active' and row.task.status not in ('cancelled', 'returned'), '来源预采购或任务已取消', status=409)
    if not for_making:
        return
    require(row.item.enabled and (row.item.code, row.item.model, row.item.unit) ==
        (row.item_snapshot['item_code'], row.item_snapshot['model'], row.item_snapshot['unit']),
        '来源物料已停用或单位已变化，请先核对档案', code='MATERIAL_SOURCE_CHANGED', status=409)
    run = row.disposition.bom_run_line.run
    require(row.disposition.source_key == row.source_key and row.disposition.bom_run_line.run.source_signature == row.source_signature,
        '来源 BOM 已变化，请重新核对预采购', code='BOM_SOURCE_CHANGED', status=409)


def selection(ctx, data, *, lock=False, sources, guards):
    ids = [row['prePurchaseId'] for row in data['items']]
    require(len(set(ids)) == len(ids), '同一预采购不能重复选择')
    query = PrePurchase.objects.all()
    if lock:
        query = query.select_for_update(of=('self',))
    rows = {row.pk: row for row in query.filter(pk__in=ids).select_related(
        'ledger', 'task__ledger', 'task_product', 'item', 'disposition__bom_run_line__run').defer('disposition__bom_run_line__run__bom_source_snapshot').order_by('pk')}
    require(len(rows) == len(ids), '预采购记录不存在或无权访问', status=404)
    groups = OrderedDict()
    authorized = set()
    for value in data['items']:
        row = rows[value['prePurchaseId']]
        require(row.kind == data.get('kind', 'purchase'), '登记类型与制单类型不一致', code='MAKING_KIND_MISMATCH', status=409)
        require(str(row.ledger_id) == str(data['ledgerId']), '一次制单仅允许同一公司账套', code='CROSS_LEDGER')
        require_source(ctx, row, authorize=row.task_id not in authorized)
        authorized.add(row.task_id)
        from .material_policy import require_balance_operator
        require_balance_operator(ctx, row, buyer=data['buyerUserId'])
        check_version(row, value['expectedVersion'])
        require(value['quantity'] <= remaining(row), '本次采购数量超过待制单余额，请刷新', code='PRE_PURCHASE_BALANCE_CHANGED', status=409)
        snap = row.item_snapshot
        key = (str(row.item_id), snap['model'], snap['unit'], value['unitPrice'], value['requiredDate'])
        group = groups.setdefault(key, {'itemId': row.item_id, 'itemCode': snap['item_code'], 'itemName': snap['item_name'],
            'model': snap['model'], 'brand': snap['brand'], 'unit': snap['unit'], 'unitPrice': value['unitPrice'],
            'requestedDueDate': value['requiredDate'], 'note': '', 'quantity': ZERO, 'extraStockQuantity': ZERO, 'sources': []})
        task_qty = min(value['quantity'], row.task_quantity-row.ordered_task_quantity)
        extra_qty = value['quantity']-task_qty
        group['quantity'] += value['quantity']
        group['extraStockQuantity'] += extra_qty
        group['sources'].append({'prePurchaseId': str(row.pk), 'taskId': str(row.task_id), 'orderNumber': row.task.number,
            'productName': row.task_product.item_name, 'sourcePath': row.source_path, 'taskQuantity': task_qty,
            'extraQuantity': extra_qty, 'requiredDate': row.required_date, 'registeredAt': row.created_at})
    require(len({row.purchaser_user_id for row in rows.values()}) == 1, '不同采购负责人的余额请分批制单', code='MIXED_PURCHASERS', status=409)
    require(len(groups) <= 500, '一张采购单最多 500 条归并明细，请减少选择')
    from .prepurchase_bom import verify, require_verified
    checks = verify(rows.values(), sources, guards)
    require_verified(checks)
    for row in rows.values():
        row.source_check = checks[str(row.pk)]
    # Supplier/business role validation is also performed by the existing draft service at commit.
    ctx.employee(data['buyerUserId'], business=True)
    from ..catalogs.models import SupplierLedgerProfile
    from ..settings.policy import require_supplier
    profile = SupplierLedgerProfile.objects.select_related('supplier').filter(pk=data['supplierProfileId']).first()
    require(profile, '供应商不存在')
    require_supplier(data['ledgerId'], profile.supplier_id)
    require_supplier_materials(profile, rows, data, lock=lock)
    lines = list(groups.values())
    content = wire({'ledgerId': data['ledgerId'], 'supplierProfileId': data['supplierProfileId'],
        'buyerUserId': data['buyerUserId'], 'approverUserId': data['approverUserId'], 'note': data['note'],
        'items': data['items'], 'lines': lines,
        'sourceBasis': {key: value['basisSignature'] for key, value in checks.items()},
        **({'kind': 'outsource'} if data.get('kind') == 'outsource' else {})})
    return rows, lines, content


def preview(ctx, data):
    ctx.require_business()
    from .prepurchase_bom import fresh_sources
    sources, guards = fresh_sources(ctx, data)
    rows, lines, content = selection(ctx, data, sources=sources, guards=guards)
    return {'kind': data.get('kind', 'purchase'), 'lines': wire(lines), 'signature': signature(content),
        'lineCount': len(lines), 'sourceChecks': [row.source_check for row in rows.values()]}


def previous(ctx, data, operation):
    old = PurchaseMakingCommand.objects.filter(operation_id=data['operationId']).first()
    canonical = {key: value for key, value in data.items() if key != 'kind' or value != 'purchase'}
    digest = signature({'operation': operation, 'data': canonical, 'operator': ctx.user_id})
    require(not old or (old.signature == digest and old.operation == operation), '操作 ID 已用于不同请求', code='IDEMPOTENCY_CONFLICT', status=409)
    return old, digest


def lock_command(operation_id):
    if connection.vendor == 'postgresql':
        key = int.from_bytes(hashlib.sha256(f'purchase-making:{operation_id}'.encode()).digest()[:8], 'big', signed=True)
        with connection.cursor() as cursor:
            cursor.execute('SELECT pg_advisory_xact_lock(%s)', [key])


def lock_scope(ctx, ledger_id, source_ids):
    ctx.require_business()
    ledger = Ledger.objects.select_for_update(no_key=True).filter(pk=ledger_id).first()
    require(ledger, '账套不存在', status=404)
    require(ledger.enabled, '账套已停用', code='LEDGER_DISABLED', status=409)
    task_ids = PrePurchase.objects.filter(pk__in=source_ids).values_list('task_id', flat=True)
    for task in ProcurementTask.objects.select_for_update(no_key=True).filter(pk__in=task_ids).order_by('pk'):
        require_task_writer(ctx, task)
    return ledger


def make(ctx, data):
    ctx.require_business()
    old, _ = previous(ctx, data, 'make')
    if old:
        from .prepurchase_bom import source_rows
        for row in source_rows([value['prePurchaseId'] for value in data['items']]):
            require_task_writer(ctx, row.task)
        return old.result
    from .prepurchase_bom import fresh_sources
    sources, guards = fresh_sources(ctx, data)
    return _make(ctx, data, sources, guards)


@policy_transaction
def _make(ctx, data, sources, guards):
    # The archive read can take time. Re-evaluate local grants inside the
    # business transaction using the same effective Auth identity/directory.
    from dataclasses import replace
    from ..access.queries import roles_for
    ctx = replace(ctx, roles=frozenset({'admin'}) if ctx.is_system_admin else
        roles_for(ctx.user_id, ctx.departments, ctx.employees))
    lock_command(data['operationId'])
    lock_scope(ctx, data['ledgerId'], [row['prePurchaseId'] for row in data['items']])
    old, digest = previous(ctx, data, 'make')
    if old:
        return old.result
    rows, groups, content = selection(ctx, data, lock=True, sources=sources, guards=guards)
    require(data['previewSignature'] and signature(content) == data['previewSignature'],
        '制单预览已变化，请重新预览', code='MAKING_PREVIEW_CHANGED', status=409)
    from .draft_services import save_purchase
    from .prepurchase_bom import persist
    for row in rows.values():
        persist(ctx, row, row.source_check)
    order = save_purchase(ctx, {'ledgerId': data['ledgerId'], 'kind': data.get('kind', 'purchase'), 'purpose': 'task',
        'supplierProfileId': data['supplierProfileId'], 'buyerUserId': data['buyerUserId'],
        'approverUserId': data['approverUserId'], 'requiredDate': min(row['requestedDueDate'] for row in groups),
        'header': {}, 'note': data['note'], 'lines': [{key: value for key, value in row.items() if key != 'sources'} for row in groups]}, from_registration=True)
    order.document_origin = 'pre_purchase'
    order.save(update_fields=['document_origin'])
    rows_by_id = {str(key): row for key, row in rows.items()}
    for group, line in zip(groups, order.lines.order_by('line_no')):
        for source in group['sources']:
            row = rows_by_id[source['prePurchaseId']]
            for kind, qty in [('task', source['taskQuantity']), ('extra_stock', source['extraQuantity'])]:
                if qty:
                    PurchaseAllocation.objects.create(ledger=order.ledger, order=order, order_line=line,
                        task=row.task, task_product=row.task_product, disposition=row.disposition, pre_purchase=row,
                        allocation_kind=kind, quantity=qty, source_required_date=row.required_date,
                        source_registered_at=row.created_at, created_by_user_id=ctx.user_id)
            row.ordered_task_quantity += source['taskQuantity']
            row.ordered_extra_quantity += source['extraQuantity']
            touch(row, ctx)
    result = {'kind': order.kind, 'purchaseOrderId': str(order.pk), 'purchaseOrderNumber': order.number, 'rowVersion': str(order.row_version)}
    PurchaseMakingCommand.objects.create(ledger=order.ledger, operation_id=data['operationId'], signature=digest,
        operation='make', result=result, created_by_user_id=ctx.user_id)
    log(ctx, order, 'pre_purchase_make', {'sources': [str(key) for key in rows]})
    return result


@policy_transaction
def adjust(ctx, pk, data):
    lock_command(data['operationId'])
    visible = PrePurchase.objects.filter(pk=pk).first()
    require(visible, '预采购不存在', status=404)
    lock_scope(ctx, visible.ledger_id, [pk])
    command_data = {**data, 'prePurchaseId': str(pk)}
    old, digest = previous(ctx, command_data, 'adjust')
    if old:
        return old.result
    row = PrePurchase.objects.select_for_update().select_related('task__ledger', 'item', 'disposition__bom_run_line__run').get(pk=pk)
    check_version(row, data['expectedVersion'])
    require_source(ctx, row, for_making=False)
    from .material_policy import require_balance_operator
    require_balance_operator(ctx, row)
    task_qty, extra = data['taskQuantity'], data['extraQuantity']
    if data['cancel']:
        task_qty, extra = row.ordered_task_quantity, row.ordered_extra_quantity
    require(row.ordered_task_quantity <= task_qty <= row.task_quantity and row.ordered_extra_quantity <= extra <= row.extra_quantity,
        '仅可减少未制单余额，已制单部分不能修改；新增需求请回备料重新核对')
    row.task_quantity, row.extra_quantity = task_qty, extra
    row.note = data['note']
    if not task_qty+extra:
        row.status = 'cancelled'
    touch(row, ctx)
    from .prepurchase_registration import legacy_quantities
    legacy_task, legacy_extra = legacy_quantities(row.disposition) if row.kind == 'outsource' else (ZERO, ZERO)
    row.disposition.quantity, row.disposition.extra_stock_quantity = task_qty+legacy_task, extra+legacy_extra
    touch(row.disposition, ctx)
    result = record(row)
    PurchaseMakingCommand.objects.create(ledger=row.ledger, operation_id=data['operationId'], signature=digest,
        operation='adjust', result=result, created_by_user_id=ctx.user_id)
    log(ctx, row, 'pre_purchase_adjust', {'note': data['note']})
    return result


@policy_transaction
def transfer(ctx, pk, data):
    ctx.require_business()
    require(data['reason'].strip(), '移交须填写原因')
    lock_command(data['operationId'])
    visible = PrePurchase.objects.filter(pk=pk).first()
    require(visible, '预采购不存在', status=404)
    lock_scope(ctx, visible.ledger_id, [pk])
    command_data = {**data, 'prePurchaseId': str(pk)}
    old, digest = previous(ctx, command_data, 'transfer')
    if old:
        return old.result
    row = PrePurchase.objects.select_for_update().select_related('task__ledger', 'item', 'disposition__bom_run_line__run').get(pk=pk)
    check_version(row, data['expectedVersion'])
    require_source(ctx, row, for_making=False)
    require(remaining(row) > 0, '该预采购没有可移交的未制单余额', status=409)
    require(ctx.can_manage_settings or ctx.user_id == row.purchaser_user_id, '仅当前采购负责人或设置管理员可移交余额', status=403)
    from .material_policy import assign
    recipient, snapshot = assign(ctx, row.item_id, row.handler_user_id, data['purchaserUserId'])
    before = {'purchaserUserId': row.purchaser_user_id, 'assignment': row.purchasing_assignment_snapshot}
    row.purchaser_user_id = recipient
    row.purchasing_assignment_snapshot = {**snapshot, 'source': 'transfer', 'reason': data['reason'], 'operatorUserId': ctx.user_id}
    touch(row, ctx)
    result = record(row)
    PurchaseMakingCommand.objects.create(ledger=row.ledger, operation_id=data['operationId'], signature=digest,
        operation='transfer', result=result, created_by_user_id=ctx.user_id)
    log(ctx, row, 'pre_purchase_transfer', {'before': before, 'after': row.purchasing_assignment_snapshot,
        'remainingQuantity': str(remaining(row))})
    return result


def release_options(ctx, pk):
    ctx.require_business()
    from .material_policy import policy, valid_purchaser
    from ..access.permissions import visible_purchases
    order = visible_purchases(ctx).filter(pk=pk, document_origin='pre_purchase').first()
    require(order, '采购单不存在', status=404)
    rules, version = policy()
    rows = PrePurchase.objects.filter(allocations__order=order).select_related('item').distinct()
    result = {}
    for row in rows:
        allowed = rules.get(str(row.item_id), [])
        recipient = row.purchaser_user_id
        if not allowed and row.purchasing_assignment_snapshot.get('allowedUserIds'):
            recipient = row.handler_user_id
        needs = not valid_purchaser(ctx, recipient) or bool(allowed and recipient not in allowed)
        needs = needs and not (len(allowed) == 1 and valid_purchaser(ctx, allowed[0]))
        value = result.setdefault(str(row.item_id), {'itemId':str(row.item_id), 'name':row.item.name,
            'code':row.item.code, 'unit':row.item.unit, 'requiresReceiver':False, 'allowedUserIds':allowed})
        value['requiresReceiver'] = value['requiresReceiver'] or needs
    return {'items':list(result.values()), 'materialRuleVersion':version,
            'employees':[{'value':str(person.get('userId') or person.get('id')),
                          'label':person.get('rawName') or person.get('name'),
                          'searchText':f"{person.get('pinyin', '')} {person.get('pinyinInitials', '')}"}
                         for person in ctx.employees if valid_purchaser(ctx, str(person.get('userId') or person.get('id')))]}


@policy_transaction
def cancel_order(ctx, pk, data):
    lock_command(data['operationId'])
    ctx.require_business()
    visible = PurchaseOrder.objects.filter(pk=pk).first()
    require(visible and visible.document_origin == 'pre_purchase', '不是预采购制单来源', status=404)
    ids = list(visible.allocations.values_list('pre_purchase_id', flat=True))
    lock_scope(ctx, visible.ledger_id, ids)
    command_data = {**data, 'orderId': str(pk)}
    old, digest = previous(ctx, command_data, 'cancel')
    if old:
        return old.result
    sources = {row.pk: row for row in PrePurchase.objects.select_for_update().filter(pk__in=ids).order_by('pk')}
    order = PurchaseOrder.objects.select_for_update(no_key=True).get(pk=pk)
    require_purchase_writer(ctx, order)
    check_version(order, data['expectedVersion'])
    require(order.status in ('draft', 'returned') and not order.ordered_at and not order.reviews.exists(),
        '已提交审批或执行的采购单不能撤销释放余额', code='EXECUTION_LOCKED', status=409)
    # All downstream business references remain protected, even when the UI did not initiate them.
    from ..warehouse.collaboration_models import WarehousePublication
    require(not WarehousePublication.objects.filter(order=order).exists() and not order.lines.filter(warehouse_feedbacks__isnull=False).exists()
        and not order.returns.exists() and not order.expense_allocations.exists() and not order.invoice_allocations.exists()
        and not order.payment_request_lines.exists() and not order.payment_requests.exists() and not order.payable_adjustments.exists() and not order.supplier_refunds.exists() and not order.settlement_policies.exists(), '采购单已有仓储或结算引用，不能撤销', code='EXECUTION_LOCKED', status=409)
    for allocation in order.allocations.all():
        row = sources[allocation.pre_purchase_id]
        if allocation.allocation_kind == 'task':
            row.ordered_task_quantity -= allocation.quantity
        else:
            row.ordered_extra_quantity -= allocation.quantity
    from .material_policy import policy, assign, valid_purchaser, freeze_order
    freeze_order(ctx, order)
    rules, rule_version = policy()
    require(not data.get('materialRuleVersion') or data['materialRuleVersion'] == rule_version,
        '物料规则已变化，请重新读取释放余额的接收人选项，草稿已保留', code='MATERIAL_RULE_CHANGED', status=409)
    for row in sources.values():
        allowed = rules.get(str(row.item_id), [])
        recipient = row.purchaser_user_id
        if not allowed and row.purchasing_assignment_snapshot.get('allowedUserIds'):
            recipient = row.handler_user_id
        if (allowed and recipient not in allowed) or not valid_purchaser(ctx, recipient):
            recipient = data.get('receivers', {}).get(str(row.item_id), '')
        recipient, snapshot = assign(ctx, row.item_id, row.handler_user_id, recipient)
        previous_owner = row.purchaser_user_id
        row.purchaser_user_id = recipient
        row.purchasing_assignment_snapshot = {**snapshot, 'source': 'cancel_release', 'operatorUserId': ctx.user_id}
        touch(row, ctx)
        log(ctx, row, 'cancel_release_assignment', {'before': previous_owner, 'after': recipient, 'ruleVersion': snapshot['ruleVersion']})
    order.status = 'cancelled'
    touch(order, ctx)
    result = {'purchaseOrderId': str(order.pk), 'status': order.status}
    PurchaseMakingCommand.objects.create(ledger=order.ledger, operation_id=data['operationId'], signature=digest,
        operation='cancel', result=result, created_by_user_id=ctx.user_id)
    log(ctx, order, 'pre_purchase_cancel_order', {'note': data['note']})
    return result
