"""Order-centred board projections; a page never splits an order's tasks."""
from collections import defaultdict
from decimal import Decimal
from django.utils.dateparse import parse_date, parse_datetime
from django.utils import timezone
from ..shared.errors import require
from ..shared.serializers import record
from .configuration import NAMES
from .task_services import readable_tasks
from .queries import summary
from .planning import statistics
from .schedule_projection import project_order

SCOPE_LABELS = {'current_done': '当前生产-生产完毕', 'current_running': '当前生产-生产中',
    'current_pending': '当前生产-待排产', 'handoff_done': '交接完毕'}


def order_header(source, workshop, people):
    documents = [x.document for x in source.sources.all()]
    document = documents[0] if documents else None
    due = source.confirmed_delivery_date or source.required_delivery_date
    snapshot = document.source_snapshot if document else {}
    return {'id': str(source.pk), 'ledgerId': str(source.ledger_id), 'ledgerName': source.ledger.name, 'number': source.number, 'name': source.title,
        'customer': document.customer_name if document else '', 'deliveryDate': due.isoformat() if due else None,
        'daysRemaining': (due - timezone.localdate()).days if due else None,
        'urgency': snapshot.get('urgency') or '普通', 'sales': people.get(document.sales_user_id, '') if document else '',
        'business': people.get(source.handler_user_id, ''), 'workshopCode': workshop, 'tasks': []}


def orders(ctx, params):
    ledger = None  # Legacy URL scope no longer partitions production.
    require(params.get('workshop','sheet') in NAMES and params.get('scope','current_pending') in SCOPE_LABELS, '车间或状态无效')
    for field in ('completedFrom','completedTo'):
        require(not params.get(field) or parse_date(params[field]) is not None, '交接查询日期无效')
    query = readable_tasks(ctx)
    query = query.select_related('workshop', 'procurement_task__ledger', 'predecessor', 'production_line__order__disposition__bom_run_line').prefetch_related(
        'execution_steps', 'reports', 'handoffs', 'allocations__task_product', 'procurement_task__sources__document', 'successors', 'warehouse_requests')
    people = {str(x.get('userId') or x.get('userid') or x.get('id')): x.get('name', '') for x in ctx.employees}
    query = list(query)
    from .process_catalog import definitions
    catalog = definitions() if any(task.scheduling_mode != 'operation' for task in query) else {}
    peers = defaultdict(list)
    for task in query:
        peers[(task.procurement_task_id, task.workshop_id)].append(task)
    for tasks in peers.values():
        for task in tasks:
            task._statistics = statistics(task, catalog=catalog)
        projection = project_order(tasks)
        for task in tasks:
            task._order_projection = projection
    groups = {}
    for task in query:
        source = task.procurement_task
        key = (str(source.pk), task.workshop.code)
        if key not in groups:
            groups[key] = order_header(source, task.workshop.code, people)
        row = summary(task)
        stat = task._statistics
        plan = task.plan_details
        products = list(task.allocations.all())
        row.update(statistics=stat, plannedDate=plan.get('plannedStart'),
            plannedEndDate=plan.get('plannedEnd') or (stat['plannedEnd'][:10] if stat['plannedEnd'] else None),
            manualStart=plan.get('manualStart', False), manualEnd=plan.get('manualEnd', False),
            isCustom=any(x.task_product.is_custom for x in products),
            personText=' '.join([x.worker_name for x in task.reports.all()] + [x.recipient_name for x in task.handoffs.all()]),
            completedAt=max(((x.occurred_at or x.created_at).isoformat() for x in task.handoffs.all() if x.decision == 'accept'), default=None),
            isFinalWorkshop=not list(task.successors.all()),
            warehouseRequests=[{'id':str(x.pk), 'status':x.status, 'error':x.sync_error, 'snapshot':x.warehouse_snapshot} for x in task.warehouse_requests.all()])
        groups[key]['tasks'].append(row)
    from .assembly_orders import pending_sources
    existing_assembly = [key[0] for key in groups if key[1] == 'assembly']
    for source in pending_sources(ctx, ledger, existing_assembly):
        task = source['task']
        groups[(str(task.pk), 'assembly')] = {**order_header(task, 'assembly', people),
            'pendingAssemblyProducts': source['products']}
    result = []
    term = params.get('q', '').strip().lower()
    for group in groups.values():
        tasks = group['tasks']
        if term and term not in ' '.join(str(x) for x in [group['number'], group['name'], group['customer'], group['sales'], group['business'], *[f"{p['name']} {p['itemCode']} {p['model']}" for p in group.get('pendingAssemblyProducts', [])], *[f"{t['itemName']} {t['itemCode']} {' '.join(p['name'] for p in t['products'])}" for t in tasks]]).lower():
            continue
        tasks.sort(key=lambda x: (x['sequence'], x['id']))
        if not tasks:
            scope = 'current_pending'
        elif all(t['status'] == 'handed_off' for t in tasks):
            scope = 'handoff_done'
        elif all(t['status'] in ('done', 'handed_off') for t in tasks) and group['workshopCode'] != 'sheet':
            scope = 'current_done'
        elif any(t['status'] in ('running', 'done', 'handed_off') for t in tasks) or all(t.get('orderScheduleState') == 'full' for t in tasks):
            scope = 'current_running'
        else:
            scope = 'current_pending'
        group.update(scope=scope, status=({'current_pending':'齐料待生产', 'current_running':'加工进行中', 'current_done':'生产完成', 'handoff_done':'订单完成移交'}[scope] if tasks else '待下发装配任务'), taskCount=len(tasks), sequence=min((t['sequence'] for t in tasks), default=0),
            completedAt=max((t['completedAt'] for t in tasks if t['completedAt']), default=None))
        result.append(group)
    person = params.get('person', '').strip().lower()
    if person:
        result = [g for g in result if any(person in t['personText'].lower() for t in g['tasks'])]
    for key, lower in [('completedFrom', True), ('completedTo', False)]:
        if params.get(key):
            result = [g for g in result if g['completedAt'] and (timezone.localtime(parse_datetime(g['completedAt'])).date().isoformat() >= params[key] if lower else timezone.localtime(parse_datetime(g['completedAt'])).date().isoformat() <= params[key])]
    counts = {code: {'total':0, 'scopes': {key:{'orders':0, 'tasks':0} for key in SCOPE_LABELS}} for code in NAMES}
    for group in result:
        count = counts[group['workshopCode']]
        count['total'] += group['taskCount']
        count['scopes'][group['scope']]['orders'] += 1
        count['scopes'][group['scope']]['tasks'] += group['taskCount']
    result = [g for g in result if g['workshopCode'] == params.get('workshop', 'sheet') and g['scope'] == params.get('scope', 'current_pending')]
    result.sort(key=lambda x:(x['sequence'], x['number'], x['id']))
    if params.get('scope') == 'handoff_done':
        result.sort(key=lambda x:x['completedAt'] or '', reverse=True)
    return result, counts
