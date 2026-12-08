"""Freeze exact document rows and enqueue them without creating local execution."""
from decimal import Decimal, ROUND_UP, localcontext
from uuid import uuid4
from django.utils import timezone
from ..access.permissions import require_task_writer, visible_tasks
from ..audit.services import log
from ..shared.errors import require
from ..shared.serializers import wire
from ..shared.services import check_version, signature, touch
from ..tasks.models import ProcurementTask
from ..tasks.mutation_guards import require_mutable
from ..bom.disposition_services import disposition_source
from ..workshops.production_sheets.models import ProductionTaskSheet
from ..assembly.models import AssemblySheet
from ..production_bridge.delivery import enqueue
from .models import ProductionSheetFreeze, ProductionSheetDispatch, ProductionSheetClaim

MODELS = {'production': ProductionTaskSheet, 'assembly': AssemblySheet}
ACTIVE = ('pending', 'received', 'withdrawing')


def sheet_for(ctx, kind, ident, *, lock=False):
    require(kind in MODELS, '任务单类型无效')
    query = MODELS[kind].objects.filter(task__in=visible_tasks(ctx))
    if not ctx.can_view_all_reserves:
        from ..access.reserve_scope import linked_records
        path = ('lines__production_line__order__disposition__bom_run_line__run__task_product'
                if kind == 'production' else 'lines__target__task_product')
        readable = linked_records(ctx, query, task_path='task_id', product_path=path)
        query = query.filter(pk__in=readable.values('pk'))
    if lock:
        query = query.select_for_update(of=('self',))
    obj = query.select_related('task', 'ledger').filter(pk=ident).first()
    require(obj, '任务单不存在或无权访问', status=404)
    return obj


def item_snapshot(row):
    require(row.item_id and row.item.enabled and row.unit and row.unit == row.item.unit,
            '来源物料已停用、缺失或基本单位已变化，请重新核对', code='SOURCE_ITEM_INVALID', status=409)
    return {'code': row.item_code, 'name': row.item_name, 'model': row.model, 'unit': row.unit}


def line_snapshot(kind, line):
    if kind == 'production':
        from ..bom.material_requirements import production_inputs
        order = line.production_line.order
        require(order.status in ('draft','issued') and order.progress_authority != 'local' and not order.external_revision,
                '来源已经执行或已由其他流程下发', code='EXECUTION_LOCKED', status=409)
        require(not line.production_line.workshop_tasks.exclude(status='cancelled').exists(), '来源已有车间执行，不能重复下发', status=409)
        run, source, inputs = production_inputs(order)
        require(source and run and not run.missing_bom, '缺少有效已确认 BOM', status=409)
        product, amount, basis = run.task_product, line.quantity, source.quantity
        output = line.production_line
        source_id, key = str(output.pk), 'production:' + str(output.pk)
    else:
        from ..assembly.materials import direct_materials
        from ..assembly.services import totals
        target = line.target
        run, inputs = direct_materials(target)
        require(run and run.confirmed_at and not run.missing_bom, '缺少有效已确认装配 BOM', status=409)
        require(line.quantity <= Decimal(totals(target)['available']), '装配可下发数量不足', status=409)
        product, amount, basis = target.task_product, line.quantity, run.product_quantity
        output = product
        source_id, key = str(target.pk), 'assembly:' + str(line.pk)
    require(run.confirmed_at and product.task_id == line.sheet.task_id and run.ledger_id == line.ledger_id,
            '任务单来源或账套不一致', status=409)
    from ..tasks.receipts import require_product_received
    require_product_received(product)
    with localcontext() as ctx:
        ctx.prec = 64
        materials = [{'runLineId': str(row.pk), 'sourcePath': row.source_level_path,
                      'sourceKey': disposition_source(row),
                      'item': item_snapshot(row), 'quantity': str((row.quantity * amount / basis).quantize(Decimal('.000001'), rounding=ROUND_UP))}
                     for row in inputs if row.quantity > 0]
    return wire({'sheetLineId': str(line.pk), 'sourceKey': key, 'sourceId': source_id,
                 'lineNo': getattr(line, 'line_no', 0), 'kind': kind, 'quantity': str(amount),
                 'item': item_snapshot(output), 'productionNumber': line.production_number,
                 'levelPath': line.level_path, 'dueDate': line.due_date, 'remark': line.remark,
                 'arrivalDate': line.arrival_date, 'productId': str(product.pk),
                 'product': {**item_snapshot(product), 'quantity': str(product.quantity)},
                 'splitKey': run.split_key, 'runId': str(run.pk), 'runVersion': run.row_version,
                 'bomSignature': run.source_signature, 'materials': materials})


def snapshot(kind, sheet):
    rows = sheet.lines.select_related('production_line__item', 'production_line__order') if kind == 'production' else sheet.lines.select_related('target__task_product__item')
    ordering = ('line_no', 'id') if kind == 'production' else ('created_at', 'id')
    lines = [line_snapshot(kind, line) for line in rows.order_by(*ordering)]
    for index, row in enumerate(lines, 1):
        row['lineNo'] = index
    header = {'number': sheet.number, 'documentDate': sheet.document_date, 'contractName': sheet.contract_name,
              'orderNumber': sheet.order_number, 'taskId': str(sheet.task_id),
              'workshop': sheet.workshop.code if kind == 'production' else 'assembly',
              'leaderUserId': sheet.leader_user_id, 'leaderName': sheet.leader_name,
              'compilerUserId': sheet.compiler_user_id, 'compilerName': sheet.compiler_name,
              'taskType': sheet.task_type, 'purposes': sheet.purposes, 'notes': sheet.notes}
    return wire({'header': header, 'lines': lines, 'sourceVersion': sheet.row_version})


def frozen(kind, sheet):
    return ProductionSheetFreeze.objects.filter(kind=kind, sheet_id=sheet.pk).first()


def require_editable(kind, sheet):
    freeze = frozen(kind, sheet)
    require(not freeze or not freeze.dispatches.filter(status__in=ACTIVE).exists(),
            '任务单已有下发明细，请先撤回全部下发后再编辑', code='SHEET_DISPATCH_LOCKED', status=409)


def projection(kind, sheet):
    freeze = frozen(kind, sheet)
    if not freeze:
        return {'version':str(sheet.row_version), 'schedulingHandoff': True, 'dispatchLocked': False, 'dispatches': [], 'lineDispatches': {}}
    rows, lines = [], {}
    for dispatch in freeze.dispatches.select_related('delivery').prefetch_related('claims').order_by('created_at', 'id'):
        row = {'id': str(dispatch.pk), 'version': str(dispatch.row_version), 'status': dispatch.status,
               'receivedAt': dispatch.received_at, 'remoteSheetId': dispatch.remote_sheet_id,
               'error': dispatch.delivery.error, 'attempts': dispatch.delivery.attempts,
               'withdrawal': dispatch.withdrawal,
               'lineIds': [str(c.sheet_line_id) for c in dispatch.claims.all()]}
        rows.append(wire(row))
        if dispatch.status in ACTIVE:
            for key in row['lineIds']:
                lines[key] = wire(row)
    return {'version':str(sheet.row_version), 'schedulingHandoff': True, 'dispatchLocked': bool(lines), 'dispatches': rows, 'lineDispatches': lines}


def dispatch(ctx, kind, sheet, data):
    ProcurementTask.objects.select_for_update().get(pk=sheet.task_id)
    sheet = MODELS[kind].objects.select_for_update().select_related('task', 'ledger').get(pk=sheet.pk)
    require_task_writer(ctx, sheet.task)
    require_mutable(task=sheet.task)
    require(sheet.ledger.enabled, '账套已停用', status=409)
    check_version(sheet, data['expectedVersion'])
    freeze = frozen(kind, sheet)
    if freeze and not freeze.dispatches.filter(status__in=ACTIVE).exists():
        freeze.snapshot = snapshot(kind, sheet)
        freeze.signature = signature(freeze.snapshot)
        touch(freeze, ctx)
    elif not freeze:
        payload = snapshot(kind, sheet)
        freeze = ProductionSheetFreeze.objects.create(ledger_id=sheet.ledger_id, kind=kind, sheet_id=sheet.pk,
            snapshot=payload, signature=signature(payload), created_by_user_id=ctx.user_id)
    freeze.runs.set({row['runId'] for row in freeze.snapshot['lines']})
    ids = {str(value) for value in data.get('lineIds', [])}
    require(len(ids) == len(data.get('lineIds', [])), '下发明细重复')
    all_rows = {row['sheetLineId']: row for row in freeze.snapshot['lines']}
    require(not ids - all_rows.keys(), '下发明细不属于当前单据', status=409)
    existing = set(ProductionSheetClaim.objects.filter(dispatch__freeze=freeze, active=True).values_list('sheet_line_id', flat=True))
    if not ids:
        ids = all_rows.keys() - {str(pk) for pk in existing}
    require(ids, '本单没有待下发明细', status=409)
    require(not ids & {str(pk) for pk in existing}, '部分明细已排队或已接收，请刷新后核对', status=409)
    selected = [row for row in freeze.snapshot['lines'] if row['sheetLineId'] in ids]
    require(not ProductionSheetClaim.objects.filter(source_key__in=[row['sourceKey'] for row in selected], active=True).exists(),
            '来源明细已通过其他任务单下发', code='SOURCE_ALREADY_DISPATCHED', status=409)
    # Revalidate mutable source versions, while retaining the frozen document rows.
    fresh = {}
    for line in sheet.lines.filter(pk__in=ids):
        row = line_snapshot(kind, line)
        row['lineNo'] = all_rows[str(line.pk)]['lineNo']
        fresh[str(line.pk)] = row
    require(all(fresh.get(row['sheetLineId']) == row for row in selected), 'BOM、数量或物料来源已变化，请撤回并重新编制',
            code='SHEET_SOURCE_CHANGED', status=409)
    ident = uuid4()
    payload = {'protocolVersion': 2, 'dispatchId': str(ident), 'sourceApp': 'procurement-management',
               'sourceLedgerId': str(sheet.ledger_id), 'sheetId': str(sheet.pk), 'kind': kind,
               'sourceVersion': freeze.snapshot.get('sourceVersion', sheet.row_version),
               'sourceSignature': freeze.signature, 'header': freeze.snapshot['header'], 'lines': selected,
               'actor': {'userId': ctx.user_id, 'actorUserId': getattr(ctx, 'actor_user_id', ctx.user_id)}}
    delivery = enqueue('task-sheets', payload, ctx.user_id, ident=ident)
    outgoing = ProductionSheetDispatch.objects.create(id=ident, ledger_id=sheet.ledger_id, freeze=freeze,
        delivery=delivery, created_by_user_id=ctx.user_id)
    for row in selected:
        ProductionSheetClaim.objects.create(ledger_id=sheet.ledger_id, dispatch=outgoing,
            sheet_line_id=row['sheetLineId'], source_key=row['sourceKey'], quantity=row['quantity'], created_by_user_id=ctx.user_id)
    touch(sheet, ctx)
    log(ctx, sheet, 'dispatch_to_scheduling', {'dispatchId': str(ident), 'lineIds': list(ids)})
    return {'id': str(outgoing.pk), 'status': outgoing.status, 'version': str(sheet.row_version), **projection(kind, sheet)}


def received(delivery, result):
    if delivery.action != 'task-sheets':
        return
    outgoing = ProductionSheetDispatch.objects.select_for_update().get(delivery=delivery)
    require(result.get('dispatchId') == str(outgoing.pk) and result.get('status') == 'received', '生产端接收回执不完整', status=502)
    if outgoing.status == 'pending': outgoing.status = 'received'
    outgoing.remote_sheet_id = result['sheetId']
    outgoing.row_version += 1
    outgoing.received_at = timezone.now()
    outgoing.save()
