"""Production owns routes and consumption allocation; receipt remains stock-neutral."""
from itertools import groupby
from uuid import uuid4
from django.utils import timezone
from ..shared.errors import require
from ..shared.services import check_version, signature, touch
from ..shared.serializers import wire
from ..catalogs.models import Item
from ..workshops.models import WorkshopResource
from ..workshops.process_routes import resolve_route
from ..workshops.process_catalog import options, definitions
from ..production_bridge.ingress import source_context, accept_batch, item
from ..production_bridge.models import ProductionSourceBinding, ProductionSourceRevision, ProductionIncomingBatch
from ..production_bridge.delivery import enqueue
from .models import ReceivedProductionLine
from .deferred import is_deferred, retire, carry_plan


def line_for(ctx, pk, lock=False):
    ctx.require_business()
    query = ReceivedProductionLine.objects.select_related('sheet', 'dispatch', 'registration', 'batch')
    if lock:
        query = query.select_for_update(of=('self',))
    row = query.filter(pk=pk, active=True).first()
    require(row, '来单明细不存在或已撤回', status=404)
    require(row.dispatch.status == 'received', '来单正在撤回，不能配置或执行', status=409)
    return row


def context(ctx, pk):
    row = line_for(ctx, pk)
    raw = row.payload
    obj = Item.objects.filter(code=raw['item']['code'], unit=raw['item']['unit']).first()
    catalog = definitions()
    route = resolve_route(obj, raw['item']['unit'], {}, assembly_only=raw['kind']=='assembly', catalog=catalog)
    return {'id': str(row.pk), 'version': str(row.row_version), 'item': raw['item'],
            'quantity': raw['quantity'], 'route': route, 'routeSignature': signature([route, options(catalog=catalog)]), 'processes': options(catalog=catalog, include=[s['processCode'] for s in route['steps']], workshop='assembly' if raw['kind']=='assembly' else None), 'materials': raw['materials'],
            'groups': [{'id': str(g.pk), 'name': g.name} for g in WorkshopResource.objects.filter(workshop__code='assembly', enabled=True)],
            'prepared': bool(row.batch_id), 'preparationPending': is_deferred(row),
            'workshop': row.sheet.header['workshop'],
            'registrationStatus': row.registration.status if row.registration_id else None}


def source_payload(row):
    raw, header = row.payload, row.sheet.header
    return {'ledgerId': str(row.sheet.source_ledger_id), 'taskId': header['taskId'],
            'productId': raw['productId'], 'splitKey': raw['splitKey'], 'orderNumber': header['orderNumber'],
            'contractName': header['contractName'], 'productDueDate': raw['dueDate'],
            'product': raw['product'], 'compilerUserId': header['compilerUserId'], 'compilerName': header['compilerName'],
            'taskType': header['taskType'], 'purposes': header['purposes'], 'outputs': [{
                'sourceLineId': raw['sourceId'], 'kind': raw['kind'], 'quantity': raw['quantity'],
                'item': raw['item'], 'levelPath': raw['levelPath'], 'inputs': raw['materials']}]}


def prepare(ctx, pk, data):
    from ..workshops.foundation import require_workshops
    require_workshops()
    row = line_for(ctx, pk, lock=True)
    check_version(row, data['expectedVersion'])
    deferred = data.get('deferConfiguration', False)
    if data.get('routeSignature') and not deferred:
        require(data['routeSignature'] == context(ctx, pk)['routeSignature'], '工艺目录或路线已变化，请重新读取并核对', code='PROCESS_SOURCE_CHANGED', status=409)
    require(not row.batch_id or is_deferred(row) and not deferred, '此明细已生成执行任务，不能重复生成', status=409)
    previous_task = retire(ctx, row) if is_deferred(row) else None
    raw, header = row.payload, row.sheet.header
    product = item(raw['item'])
    route = resolve_route(product, product.unit, {}, [] if deferred else data['steps'], assembly_only=raw['kind']=='assembly' and not deferred)
    require(deferred or route['canIssue'], '请选择有效实际工序并核对物料单位', code='PROCESS_ROUTE_REQUIRED', status=409)
    selected = {str(m['runLineId']): m['routePosition'] for m in data['materials']}
    require(deferred and not selected or len(selected) == len(data['materials']) and set(selected) == {m['runLineId'] for m in raw['materials']},
            '请为全部冻结用料选择实际耗用工序', status=409)
    require(all(type(pos) is int and 0 <= pos < len(route['steps']) for pos in selected.values()), '耗料工序不在实际路线内')
    source = source_payload(row)
    external = str(row.sheet.source_ledger_id) + ':' + raw['sourceKey']
    binding = ProductionSourceBinding.objects.filter(external_id=external).first()
    if not binding:
        # Reuse an older source-only synchronization through its formal identity,
        # without manufacturing a second source product or execution.
        old = ProductionSourceBinding.objects.filter(payload__ledgerId=source['ledgerId'], payload__productId=source['productId'],
            payload__splitKey=source['splitKey'], batches__isnull=True).exclude(
                product__task__status__in=('cancelled','archived','closed')).select_related('product').first()
        if old:
            binding = ProductionSourceBinding.objects.create(external_id=external, product=old.product,
                revision=1, signature=signature(source), payload=source, created_by_user_id=ctx.user_id)
    revision = (binding.revision + 1) if binding else 1
    digest = signature(source)
    envelope = {'sourceApp': 'procurement-management', 'externalId': external, 'sourceRevision': revision,
                'sourceSignature': digest, 'payload': source}
    from ..production_bridge.source_withdrawal import require_active
    require_active(external)
    source_context(envelope)
    binding = ProductionSourceBinding.objects.get(external_id=external)
    historical = ProductionSourceRevision.objects.get(binding=binding, revision=revision)
    if not deferred:
        historical.route_conditions = {**historical.route_conditions,
            signature([raw['sourceId'], route['routeVersion'], route['steps']]): {**route, 'canIssue': True}}
        historical.save(update_fields=['route_conditions'])
    ident, executions = uuid4(), []
    sheets = {}
    segments = [(code, list(steps)) for code, steps in groupby(route['steps'], key=lambda step: step['workshopCode'])]
    if deferred:
        segments = [(header['workshop'], [])]
    for segment, (code, steps) in enumerate(segments):
        steps = list(steps)
        executions.append({'id': str(uuid4()), 'workshop': code, 'segment': segment, 'positions': [s['routePosition'] for s in steps]})
        sheets[code] = {'number': header['number'][:55] + '@' + str(ident)[:8] + ':' + code,
                        'leaderUserId': header['leaderUserId'], 'leaderName': header['leaderName'],
                        **({'groupId': str(data.get('groupId') or '')} if code=='assembly' else {})}
    materials = []
    for material in ([] if deferred else raw['materials']):
        pos = selected[material['runLineId']]
        execution = next(e for e in executions if pos in e['positions'])
        materials.append({**material, 'taskId': execution['id'], 'feedingLineId': str(uuid4()), 'routePosition': pos, 'claims': []})
    payload = wire({'batchId': str(ident), 'documentDate': header['documentDate'], 'sheets': sheets,
        **({'planningOnly': True} if deferred else {}),
        'lines': [{'sourceLineId': raw['sourceId'], 'kind': raw['kind'], 'quantity': raw['quantity'],
                   'productionNumber': raw['productionNumber'], 'executionNumber': raw['productionNumber'][:55]+'@'+str(ident)[:12], 'route': route, 'materialReadyDate': raw['arrivalDate'],
                   'materials': raw['materials'] if deferred else materials, 'executions': executions}]})
    result = accept_batch({**envelope, 'payload': payload}, planning_workshop=header['workshop'] if deferred else None)
    row.batch_id = ident
    row.registration = None if deferred else enqueue('execution-register', {'dispatchId': str(row.dispatch_id),
        'sheetLineId': str(row.source_line_id), 'sourceSignature': row.sheet.source_signature,
        'batchId': str(ident), 'payload': payload, 'actor': {'userId': ctx.user_id, 'actorUserId': getattr(ctx, 'actor_user_id', ctx.user_id)}}, ctx.user_id)
    touch(row, ctx)
    carry_plan(ctx, previous_task, result['taskIds'])
    from ..audit.services import log
    log(ctx, row, 'prepare_received_sheet', {'batchId': str(ident), 'sourceLineId': str(row.source_line_id)})
    return {**result, 'version': str(row.row_version), 'preparationPending': deferred,
            'registrationStatus': None if deferred else 'pending',
            **({'replacedTaskIds': [str(previous_task.pk)], 'message': '工艺已补齐，原待配置任务已归档；相同车间仅有一个新任务时沿用生效日期，旧草案须重新核对。'} if previous_task else {})}
