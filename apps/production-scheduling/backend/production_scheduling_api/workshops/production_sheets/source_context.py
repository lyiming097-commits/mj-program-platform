"""Read-only grouping context; document snapshots remain authoritative for printing."""
import json
from django.db.models import Prefetch
from ..models import WorkshopTask


def with_source_context(query, prefix=''):
    executions = WorkshopTask.objects.exclude(status='cancelled').select_related('workshop').prefetch_related(
        'allocations__task_product').order_by('route_segment', 'id')
    return query.select_related(prefix + 'order__disposition__bom_run_line__run__task_product').prefetch_related(
        Prefetch(prefix + 'workshop_tasks', queryset=executions, to_attr='sheet_executions'))


def product_context(product):
    return {'id': str(product.pk), 'lineNo': product.line_no, 'code': product.item_code,
            'name': product.item_name, 'model': product.model, 'unit': product.unit,
            'quantity': str(product.quantity)}


def source_context(line, workshop):
    order = line.order
    executions = [row for row in line.sheet_executions
                  if row.ledger_id == line.ledger_id and row.procurement_task_id == order.task_id
                  and row.workshop.ledger_id == line.ledger_id and row.workshop.code == workshop]
    products = {}
    if order.disposition_id:
        run = order.disposition.bom_run_line.run
        if run.ledger_id == line.ledger_id and run.task_product.task_id == order.task_id:
            products[run.task_product_id] = run.task_product
    if not products:
        for execution in executions:
            for allocation in execution.allocations.all():
                product = allocation.task_product
                if allocation.ledger_id == line.ledger_id and product.task_id == order.task_id:
                    products[product.pk] = product
    # Serial process segments describe one output; never sum their quantities.
    process = [{'operations': row.operations,
                'steps': [{key: step.get(key) for key in ('processCode', 'name', 'workshopCode')}
                          for step in row.route_snapshot.get('steps', [])]}
               for row in executions if row.operations]
    process_key = json.dumps(process, sort_keys=True, ensure_ascii=False) if process else ''
    if executions:
        statuses = {row.status for row in executions}
        if statuses <= {'done', 'handed_off'}:
            status = 'handed_off' if statuses == {'handed_off'} else 'done'
        elif statuses.intersection({'running', 'done', 'handed_off'}):
            status = 'running'
        elif 'scheduled' in statuses:
            status = 'scheduled'
        else:
            status = 'pending'
    else:
        status = order.status
    return {'sourceProducts': [product_context(product) for product in sorted(products.values(), key=lambda p: (p.line_no, str(p.pk)))],
            'productionOrderId': str(order.pk), 'productionStatus': status,
            'processKey': process_key,
            'processName': ' → '.join(' / '.join(row.operations) for row in executions) or '工艺未确定'}
