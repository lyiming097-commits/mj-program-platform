"""Project issued production and assembly documents without creating APS tasks."""
from collections import Counter, defaultdict
from decimal import Decimal
from uuid import UUID

from django.db.models import CharField, Count, Exists, OuterRef, Q, Value, UUIDField
from django.db.models.functions import Cast
from django.db.models.fields.json import KeyTextTransform
from django.db.models import F
from ...task_handoff import queries as received
from django.shortcuts import get_object_or_404

from ...access.permissions import visible_tasks
from ...assembly.models import AssemblySheet, AssemblySheetLine
from ...shared.errors import require
from ..models import WorkshopTask
from ..production_sheets.models import ProductionSheetExecution, ProductionTaskSheet, ProductionTaskSheetLine
from . import queries as q, task_list


KINDS = {
    'production': (ProductionTaskSheet, ProductionTaskSheetLine),
    'assembly': (AssemblySheet, AssemblySheetLine),
}


def sheets(ctx, kind, data):
    model, lines = KINDS[kind]
    query = model.objects.filter(task__in=visible_tasks(ctx), issued_at__isnull=False)
    workshop = data.get('workshop')
    if kind == 'assembly':
        query = query.filter(status='issued')
        if workshop and workshop != 'assembly':
            return query.none()
    else:
        query = query.exclude(lines__issued_executions__task__integration__batch__status='cancelled')
        if workshop:query = query.filter(workshop__code=workshop)
    # Internal execution sheets belonging to a canonical received document never
    # become duplicate list rows. Cancelled history remains in its audit tables.
    if kind == 'production':
        query = query.exclude(lines__issued_executions__task__integration__batch__received_lines__isnull=False)
    else:
        query = query.exclude(lines__workshop_tasks__integration__batch__received_lines__isnull=False)
    if term := data.get('q'):
        fields = ('item_code', 'item_name') if kind == 'production' else (
            'specification_snapshot__code', 'specification_snapshot__name')
        matches = Q(production_number__icontains=term)
        for field in fields:
            matches |= Q(**{field + '__icontains': term})
        query = query.filter(Q(number__icontains=term) | Q(contract_name__icontains=term)
                             | Q(order_number__icontains=term)
                             | Exists(lines.objects.filter(sheet_id=OuterRef('pk')).filter(matches)))
    return query.select_related('workshop') if kind == 'production' else query


def header(sheet, kind, source=None):
    workshop = sheet.workshop.code if kind == 'production' else 'assembly'
    return {
        'id': str(sheet.pk), 'kind': kind, 'number': sheet.number,
        'orderId': str(sheet.task_id), 'orderNumber': sheet.order_number,
        'contractName': sheet.contract_name, 'documentDate': sheet.document_date,
        'issuedAt': sheet.issued_at, 'workshop': workshop, 'workshopName': q.CODES[workshop],
        'leaderName': sheet.leader_name, 'compilerName': sheet.compiler_name,
        'source': source or {'sourceApp': 'production-scheduling', 'externalId': str(sheet.pk),
                   'sourceRevision': str(sheet.row_version)},
    }


def line_facts(ctx, documents, plan):
    """Use flat rows for the summary. Hydrate execution details only on demand."""
    lines = {}
    task_links = defaultdict(list)
    ids = {kind: [row.pk for code, row in documents if code == kind] for kind in KINDS}
    for kind, (_, model) in KINDS.items():
        for pk, sheet_id, due in model.objects.filter(sheet_id__in=ids[kind]).values_list('pk', 'sheet_id', 'due_date'):
            lines[(kind, pk)] = (str(sheet_id), due)
    for task_id, line_id in ProductionSheetExecution.objects.filter(
            line__sheet_id__in=ids['production']).values_list('task_id', 'line_id'):
        task_links[task_id].append(('production', line_id))
    for task_id, line_id in WorkshopTask.objects.filter(
            assembly_line__sheet_id__in=ids['assembly']).values_list('pk', 'assembly_line_id'):
        task_links[task_id].append(('assembly', line_id))
    by_line = defaultdict(list)
    for row in task_list.facts(ctx, {}, plan, task_ids=task_links.keys()):
        for key in task_links[UUID(row['id'])]:
            by_line[key].append(row)
    grouped = defaultdict(dict)
    for (kind, line_id), (sheet_id, due) in lines.items():
        grouped[(kind, sheet_id)][line_id] = (due, by_line[kind, line_id])
    return grouped


def completed(tasks):
    return bool(tasks) and all(task['executionState'] == 'done' for task in tasks)


def summary(lines):
    tasks = {row['id']: row for _, rows in lines.values() for row in rows}.values()
    starts = [row['start'] for row in tasks if row['start']]
    ends = [row['end'] for row in tasks if row['end']]
    missing = sum(not rows for _, rows in lines.values())
    full = bool(tasks) and not missing and all(row['scheduleState'] == 'full' for row in tasks)
    done = sum(completed(rows) for _, rows in lines.values())
    unmeasured = bool(missing) or any(row['remainingHours'] is None for row in tasks)
    locked = sum(row['locked'] for row in tasks)
    risks = Counter(risk['code'] for row in tasks for risk in row['riskDetails'])
    if missing:
        risks['execution'] = missing
    return {
        'lineCount': len(lines), 'completedLineCount': done,
        'taskCount': len(tasks), 'eligibleTaskCount': sum(row['canSchedule'] and not row['inDraft'] for row in tasks),
        'due': min((due for due, _ in lines.values() if due), default=None),
        'start': min(starts, default=None), 'end': max(ends, default=None),
        'scheduleState': 'full' if full else 'partial' if starts or ends else 'none',
        'executionState': 'done' if lines and len(lines) == done else
                          'running' if any(row['executionState'] != 'pending' for row in tasks) else 'pending',
        'priority': max((row['priority'] for row in tasks), default=0),
        'locked': 'partial' if 0 < locked < len(tasks) or (locked and missing) else 'true' if locked else 'false',
        'remainingHours': None if unmeasured else q.text_number(sum(
            (Decimal(row['remainingHours']) for row in tasks), Decimal(0))),
        'riskDetails': [{'code': code, 'count': count} for code, count in sorted(risks.items())],
        'missingExecutionCount': missing,
    }


def matches(row, data):
    due = row['due']
    if data.get('dueStart') and (not due or due < data['dueStart']):
        return False
    if data.get('dueEnd') and (not due or due > data['dueEnd']):
        return False
    for key in ('scheduleState', 'executionState', 'priority', 'locked'):
        if data.get(key, '') != '' and str(row[key]) != data[key]:
            return False
    risks = {entry['code'] for entry in row['riskDetails']}
    risk = data.get('risk')
    if risk and not (risks if risk == 'any' else risk in risks):
        return False
    return task_list.metric_matches({**row, 'risks': risks}, data.get('metric')) and (
        not data.get('state') or {
            'unscheduled': row['scheduleState'] != 'full' and row['executionState'] == 'pending',
            'scheduled': row['scheduleState'] == 'full',
            'running': row['executionState'] == 'running', 'done': row['executionState'] == 'done',
        }[data['state']])


def ordered(rows, data):
    rows.sort(key=lambda row: (row['id'], row['kind']))
    sort = data['sort']
    if sort == 'priority':
        rows.sort(key=lambda row: -row['priority'])
    elif sort in ('due', '-due'):
        rows.sort(key=lambda row: str(row['due'] or ''), reverse=sort.startswith('-'))
        rows.sort(key=lambda row: row['due'] is None)
    elif sort in ('hours', '-hours'):
        rows.sort(key=lambda row: Decimal(row['remainingHours'] or 0), reverse=sort.startswith('-'))
        rows.sort(key=lambda row: row['remainingHours'] is None)
    else:
        rows.sort(key=lambda row: row['issuedAt'], reverse=True)
    if data.get('group') == 'order':
        rows.sort(key=lambda row: (row['orderNumber'], row['orderId']))


DERIVED_FILTERS = ('dueStart', 'dueEnd', 'scheduleState', 'executionState', 'priority', 'locked',
                   'risk', 'metric', 'state')


def page_window(total, data):
    size = data['pageSize']
    pages = max(1, (total + size - 1) // size)
    number = min(pages, data['page'])
    return number, size, pages, (number - 1) * size


def page_result(rows, counts, total, number, size, pages):
    on_page = Counter(row['orderId'] for row in rows)
    return {'items': rows, 'total': total, 'page': number, 'pageSize': size, 'totalPages': pages,
            'groupMeta': [{'id': pk, 'total': counts[pk], 'pageCount': count} for pk, count in on_page.items()]}


def summarize(ctx, documents, plan):
    incoming = [sheet for kind,sheet in documents if kind.startswith('received-')]
    local = [(kind,sheet) for kind,sheet in documents if not kind.startswith('received-')]
    if incoming:
        indexed = {row['id']:row for row in received.summarize(ctx,incoming,plan)}
        indexed.update({row['id']:row for row in summarize(ctx,local,plan)})
        return [indexed[str(sheet.pk)] for _,sheet in documents]
    facts = line_facts(ctx, documents, plan)
    from ...production_bridge.models import ProductionSourceBinding
    sources={str(b.product.task_id):{'sourceApp':'procurement-management','externalId':b.external_id,'sourceRevision':str(b.revision),'sourceLedgerId':b.payload['ledgerId'],'sourceOrderId':b.payload['taskId']} for b in ProductionSourceBinding.objects.filter(product__task_id__in=[sheet.task_id for _,sheet in documents]).select_related('product')}
    return [{**header(sheet, kind, sources.get(str(sheet.task_id))), **summary(facts[kind, str(sheet.pk)])} for kind, sheet in documents]


def issued_page(ctx, data, plan, sources):
    headers = []
    for kind,query in sources.items():
        if kind.startswith('received-'):
            query=query.annotate(task_id=Cast(KeyTextTransform('taskId','header'),UUIDField()), order_number=KeyTextTransform('orderNumber','header'), issued_at=F('received_at'))
        headers.append(query.order_by().annotate(sheet_kind=Value(kind,output_field=CharField())).values_list('pk','task_id','order_number','issued_at','sheet_kind'))
    ordering=['order_number','task_id'] if data.get('group')=='order' else []
    combined=headers[0].union(*headers[1:],all=True).order_by(*ordering,'-issued_at','pk','sheet_kind')
    total=combined.count()
    number,size,pages,offset=page_window(total,data)
    window=list(combined[offset:offset+size]); documents={}; counts=Counter()
    order_ids={order for _,order,_,_,_ in window}
    for kind,query in sources.items():
        ids=[pk for pk,_,_,_,code in window if code==kind]
        documents.update(((kind,row.pk),row) for row in query.filter(pk__in=ids))
        if kind.startswith('received-'):
            query=query.annotate(task_id=Cast(KeyTextTransform('taskId','header'),UUIDField()))
        for order,count in query.filter(task_id__in=order_ids).order_by().values_list('task_id').annotate(total=Count('pk',distinct=True)):
            counts[str(order)]+=count
    rows=summarize(ctx,[(kind,documents[kind,pk]) for pk,_,_,_,kind in window],plan)
    return page_result(rows,counts,total,number,size,pages)


def page(ctx, data, plan):
    sources = {kind: sheets(ctx, kind, data) for kind in KINDS}
    sources.update({'received-'+kind:received.sheets(ctx,kind,data) for kind in KINDS})
    if data['sort'] == 'sequence' and not any(data.get(key) for key in DERIVED_FILTERS):
        return issued_page(ctx, data, plan, sources)
    documents = [(kind, sheet) for kind, query in sources.items() for sheet in query]
    rows = [row for row in summarize(ctx, documents, plan) if matches(row, data)]
    ordered(rows, data)
    total = len(rows)
    number, size, pages, offset = page_window(total, data)
    counts = Counter(row['orderId'] for row in rows)
    return page_result(rows[offset:offset + size], counts, total, number, size, pages)


def execution_rows(ctx, lines, ids=None):
    rows = {row['id']: row for _, tasks in lines.values() for row in tasks}
    selected = [row for pk, row in rows.items() if ids is None or pk in ids]
    return {row['id']: row for row in task_list.hydrate(ctx, selected)}


def locate(ctx, kind, pk):
    """Resolve the canonical, visible issued document without execution projection."""
    incoming=received.sheets(ctx,kind,{}).filter(pk=pk).first()
    if incoming:
        return incoming, True
    return get_object_or_404(sheets(ctx, kind, {}), pk=pk), False


def detail(ctx, kind, pk, plan):
    sheet, incoming = locate(ctx, kind, pk)
    if incoming:
        return received.detail(ctx,sheet,plan)
    facts = line_facts(ctx, [(kind, sheet)], plan)[kind, str(pk)]
    by_task = execution_rows(ctx, facts)
    from ...material_availability import requirements_for_tasks
    requirement_rows = requirements_for_tasks(list(WorkshopTask.objects.filter(pk__in=by_task).select_related('workshop')))
    ordering = ('line_no', 'id') if kind == 'production' else ('created_at', 'id')
    lines = []
    for index, line in enumerate(sheet.lines.order_by(*ordering), 1):
        if kind == 'assembly':
            item = line.specification_snapshot
        else:
            item = {'code': line.item_code, 'name': line.item_name, 'model': line.model, 'unit': line.unit}
        _, tasks = facts[line.pk]
        lines.append({'id': str(line.pk), 'lineNo': getattr(line, 'line_no', index), 'levelPath': line.level_path,
                      'itemCode': item.get('code'), 'itemName': item.get('name'), 'model': item.get('model'),
                      'unit': item.get('unit'), 'quantity': str(line.quantity), 'arrivalDate': line.arrival_date,
                      'productionNumber': line.production_number, 'dueDate': line.due_date, 'remark': line.remark,
                      'materialRequirements': list({r['key']: r for task in tasks for r in requirement_rows.get(task['id'], [])}.values()),
                      'executions': [by_task[task['id']] for task in tasks]})
    from ...production_bridge.models import ProductionSourceBinding
    binding=ProductionSourceBinding.objects.filter(product__task_id=sheet.task_id).first()
    origin={'sourceApp':'procurement-management','externalId':binding.external_id,'sourceRevision':str(binding.revision),'sourceLedgerId':binding.payload['ledgerId'],'sourceOrderId':binding.payload['taskId']} if binding else None
    return {**header(sheet, kind, origin), **summary(facts), 'lines': lines,
            'taskType': sheet.task_type, 'purposes': sheet.purposes, 'notes': sheet.notes}
