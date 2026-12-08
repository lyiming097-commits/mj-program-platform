"""Validate production-owned execution against the immutable procurement source."""
from decimal import Decimal
from types import SimpleNamespace
from uuid import UUID
from django.db import transaction
from django.utils import timezone
from ..catalogs.models import Ledger
from ..shared.errors import require
from ..shared.services import touch
from ..production_bridge.delivery import receive
from ..production_bridge.models import ProductionReleaseIntent, ProductionReleaseBatch, ProductionExternalExecution
from ..production_bridge.warehouse_bridge import sync_feeding
from ..workshops.models import WorkshopTask, ProductionAllocation
from ..production.models import ProductionLine
from ..assembly.models import AssemblySheetLine
from ..bom.models import BomRun
from .models import ProductionSheetDispatch, ProductionSheetClaim
from .workshops import reference

ACTOR = SimpleNamespace(user_id='service:production-scheduling', actor_user_id='service:production-scheduling', is_proxy=False)


def register(data):
    try:
        for key in ('operationId', 'dispatchId', 'sheetLineId', 'batchId'): UUID(str(data[key]))
    except (ValueError, TypeError, KeyError): require(False, '执行关联身份无效')
    outgoing = ProductionSheetDispatch.objects.filter(pk=data['dispatchId']).first()
    require(outgoing, '下发记录不存在', status=404)
    with transaction.atomic():
        Ledger.objects.select_for_update().get(pk=outgoing.ledger_id)
        outgoing = ProductionSheetDispatch.objects.select_for_update().select_related('freeze').get(pk=outgoing.pk)
        def apply():
            require(outgoing.status in ('pending', 'received'), '下发已撤回或正在撤回，不能建立执行关联', status=409)
            require(data.get('sourceSignature') == outgoing.freeze.signature, '任务单冻结来源已变化', status=409)
            claim = ProductionSheetClaim.objects.select_for_update().filter(dispatch=outgoing, sheet_line_id=data['sheetLineId'], active=True).first()
            require(claim, '明细不属于有效下发', status=409)
            if claim.batch_id:
                require(str(claim.batch_id) == data['batchId'] and claim.batch.payload == data.get('payload'), '已关联其他执行批次', status=409)
                return {'batchId': data['batchId'], 'status': 'registered'}
            raw = next(row for row in outgoing.freeze.snapshot['lines'] if row['sheetLineId']==str(claim.sheet_line_id))
            payload = data.get('payload')
            require(isinstance(payload, dict) and payload.get('batchId') == data['batchId'] and isinstance(payload.get('lines'), list) and len(payload['lines']) == 1,
                    '执行批次须准确对应一条已下发明细')
            line = payload['lines'][0]
            require(line.get('sourceLineId') == raw['sourceId'] and line.get('kind') == raw['kind'] and line.get('quantity') == raw['quantity'] and line.get('productionNumber') == raw['productionNumber'],
                    '执行数量或来源与冻结明细不一致', status=409)
            materials, executions, route = line.get('materials'), line.get('executions'), line.get('route')
            require(isinstance(materials, list) and isinstance(executions, list) and executions and isinstance(route, dict) and route.get('steps'), '执行工艺与用料不完整')
            expected = {m['runLineId']: m for m in raw['materials']}
            require(len(materials) == len(expected) and {m.get('runLineId') for m in materials} == set(expected), '执行用料与冻结来源不一致', status=409)
            ids = [e['id'] for e in executions]
            require(len(ids) == len(set(ids)), '执行任务身份重复')
            for ident in ids:
                try: UUID(ident)
                except (ValueError, TypeError): require(False, '执行任务身份无效')
            require([pos for e in executions for pos in e['positions']] == list(range(len(route['steps']))), '执行工序段不完整')
            for m in materials:
                original = expected[m['runLineId']]
                require(all(m.get(k) == original[k] for k in ('item','quantity','sourceKey','sourcePath')) and
                        any(e['id']==m.get('taskId') and m.get('routePosition') in e['positions'] for e in executions), '用料数量、路径或耗用工序不一致', status=409)
            run = BomRun.objects.select_related('task_product__task').get(pk=raw['runId'])
            require(run.source_signature == raw['bomSignature'] and run.confirmed_at, 'BOM 来源已变化', status=409)
            intent, created = ProductionReleaseIntent.objects.get_or_create(product=run.task_product, split_key=run.split_key,
                defaults={'ledger_id':run.ledger_id, 'run':run, 'config':{}, 'status':'active', 'created_by_user_id':ACTOR.user_id})
            require(intent.run_id == run.pk, '执行来源与当前登记版本不一致', status=409)
            batch = ProductionReleaseBatch.objects.create(id=data['batchId'], ledger_id=run.ledger_id, intent=intent,
                source_line_id=raw['sourceId'] if raw['kind']=='production' else None,
                assembly_target_id=raw['sourceId'] if raw['kind']=='assembly' else None,
                quantity=raw['quantity'], payload=payload, status='accepted', delivery=outgoing.delivery, created_by_user_id=ACTOR.user_id)
            source = ProductionLine.objects.select_related('order').get(pk=raw['sourceId']) if raw['kind']=='production' else None
            assembly = AssemblySheetLine.objects.get(pk=claim.sheet_line_id) if raw['kind']=='assembly' else None
            predecessor = None
            for index, execution in enumerate(executions):
                workshop = reference(run.ledger_id, execution['workshop'], ACTOR)
                steps = [route['steps'][pos] for pos in execution['positions']]
                require(steps and all(step['workshopCode'] == workshop.code for step in steps) and execution['segment']==index, '执行车间工序段不一致')
                task = WorkshopTask.objects.create(id=execution['id'], ledger_id=run.ledger_id, workshop=workshop,
                    procurement_task=run.task_product.task, production_line=source, assembly_line=assembly, predecessor=predecessor,
                    item_code=raw['item']['code'], item_name=raw['item']['name'], unit=raw['item']['unit'], quantity=raw['quantity'],
                    required_date=raw['dueDate'], issued_at=timezone.now(), scheduling_mode='operation', route_segment=index,
                    route_snapshot=route, operations=[step['name'] for step in steps], operation_totals=['0']*len(steps),
                    external_batch_id=batch.pk, created_by_user_id=ACTOR.user_id)
                ProductionExternalExecution.objects.create(ledger_id=run.ledger_id, batch=batch, task=task, created_by_user_id=ACTOR.user_id)
                ProductionAllocation.objects.create(ledger_id=run.ledger_id, workshop_task=task, task_product=run.task_product,
                    quantity=raw['quantity'], created_by_user_id=ACTOR.user_id)
                predecessor = task
            if source:
                # The scheduling projection aggregates formal execution segments;
                # "external" is the older imported-snapshot mode and would keep
                # line completion at zero after receiving reports and handoffs.
                source.order.status='issued'; source.order.progress_authority='scheduling'; touch(source.order, ACTOR)
            sync_feeding(batch)
            claim.batch=batch; touch(claim, ACTOR)
            from ..audit.services import log
            log(ACTOR, batch, 'production_execution_registered', {'dispatchId': str(outgoing.pk), 'actor': data.get('actor')})
            return {'batchId': str(batch.pk), 'status': 'registered'}
        return receive('execution-register', data, apply)
