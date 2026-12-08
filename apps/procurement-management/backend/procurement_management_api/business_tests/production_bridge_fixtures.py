"""Frozen historical protocol fixture. Never used by runtime code or planners."""
from uuid import uuid4
from django.utils import timezone
from ..production_bridge.models import ProductionReleaseBatch
from ..production_bridge.delivery import enqueue
from ..production_bridge.warehouse_bridge import sync_feeding


def historical_batch(intent, source, material, steps):
    batch_id, task_id, feeding_id = uuid4(), str(uuid4()), str(uuid4())
    day = timezone.localdate().isoformat()
    product = intent.product
    intent.route_context = {**intent.route_context, 'sourcePayload': {
        'productDueDate': day, 'taskType': 'standard', 'purposes': ['发货生产'],
        'orderNumber': product.task.number, 'contractName': product.task.title,
        'compilerUserId': 'buyer', 'compilerName': 'buyer',
        'product': {'id': str(product.pk), 'code': product.item_code,
                    'name': product.item_name, 'unit': product.unit}}}
    intent.save()
    payload = {'batchId': str(batch_id), 'documentDate': day,
        'sheets': {'wood': {'leaderUserId': 'production', 'leaderName': 'production', 'number': 'HISTORY-'+str(batch_id)}},
        'lines': [{'sourceLineId': str(source.order.disposition.bom_run_line_id),
            'kind': 'production', 'quantity': str(source.quantity), 'productionNumber': 'HISTORY-'+str(batch_id),
            'route': {'steps': steps}, 'materialReadyDate': day,
            'executions': [{'id': task_id, 'workshop': 'wood', 'segment': 0, 'positions': [0]}],
            'materials': [{'runLineId': str(material.pk), 'quantity': str(material.quantity),
                'item': {'id': str(material.item_id), 'code': material.item_code,
                         'name': material.item_name, 'unit': material.unit, 'model': material.model},
                'claims': [], 'taskId': task_id, 'feedingLineId': feeding_id, 'routePosition': 0}]}]}
    batch = ProductionReleaseBatch.objects.create(id=batch_id, ledger_id=intent.ledger_id,
        intent=intent, source_line=source, quantity=source.quantity, payload=payload,
        status='accepted', created_by_user_id='buyer')
    # Seed the already-issued identities directly. There is no runtime factory
    # for creating automatic batches or their execution proxies any more.
    from ..workshops.models import Workshop, WorkshopTask, ProductionAllocation
    from ..workshops.process_routes import freeze_steps
    from ..production_bridge.models import ProductionExternalExecution
    from ..production_bridge.warehouse_bridge import ACTOR
    from ..shared.services import touch
    task=WorkshopTask.objects.create(id=task_id,ledger_id=intent.ledger_id,
        workshop=Workshop.objects.get(ledger_id=intent.ledger_id,code='wood'),
        procurement_task=product.task,production_line=source,item_name=source.item_name,
        item_code=source.item_code,unit=source.unit,quantity=source.quantity,
        scheduling_mode='operation',external_batch_id=batch.pk,route_segment=0,
        required_date=day,issued_at=timezone.now(),route_snapshot={'steps':steps},
        operations=[step['name'] for step in steps],operation_totals=['0']*len(steps),
        plan_details={'executionAuthority':'production-scheduling','materialReadyDate':day},created_by_user_id='buyer')
    ProductionAllocation.objects.create(ledger_id=intent.ledger_id,workshop_task=task,
        task_product=product,quantity=source.quantity,created_by_user_id='buyer')
    freeze_steps(ACTOR,task,{'steps':steps},steps)
    ProductionExternalExecution.objects.create(ledger_id=intent.ledger_id,batch=batch,task=task,created_by_user_id='buyer')
    order=source.order;order.progress_authority='scheduling';order.status='issued';touch(order,ACTOR)
    sync_feeding(batch)
    batch.delivery = enqueue('batches', {'payload': payload}, ident=batch_id)
    batch.delivery.status, batch.delivery.result = 'sent', {'batchId': str(batch_id)}
    batch.delivery.save(); batch.save()
    return batch
