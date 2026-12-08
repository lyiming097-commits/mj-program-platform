"""Canonical received documents, including lines with no execution association."""
from collections import defaultdict
from datetime import date
from django.db.models import Q, Exists, OuterRef
from ..workshops.aps import task_list
from .models import ReceivedProductionSheet, ReceivedProductionLine
from .deferred import is_deferred


def sheets(ctx, kind, data):
    ctx.require_business()
    query = ReceivedProductionSheet.objects.filter(kind=kind, lines__active=True).distinct()
    if code := data.get('workshop'):
        query = query.filter(header__workshop=code)
    if term := data.get('q'):
        line = ReceivedProductionLine.objects.filter(sheet=OuterRef('pk'), active=True).filter(
            Q(payload__item__code__icontains=term) | Q(payload__item__name__icontains=term) |
            Q(payload__productionNumber__icontains=term))
        query = query.filter(Q(header__number__icontains=term) | Q(header__orderNumber__icontains=term) |
            Q(header__contractName__icontains=term) | Exists(line))
    return query


def header(sheet):
    from ..workshops.aps.queries import CODES
    h = sheet.header
    return {'id': str(sheet.pk), 'kind': sheet.kind, 'receivedDocument': True, 'version': str(sheet.row_version),
            'number': h['number'], 'orderId': h['taskId'], 'orderNumber': h['orderNumber'],
            'contractName': h['contractName'], 'documentDate': h['documentDate'], 'issuedAt': sheet.received_at,
            'workshop': h['workshop'], 'workshopName': CODES[h['workshop']], 'leaderName': h['leaderName'],
            'compilerName': h['compilerName'], 'source': {'sourceApp': sheet.source_app,
                'sourceSheetId': str(sheet.source_sheet_id), 'sourceLedgerId': str(sheet.source_ledger_id),
                'sourceRevision': str(sheet.source_version), 'sourceOrderId': h['taskId']}}


def facts(ctx, documents, plan):
    from ..production_bridge.models import ProductionIntegratedExecution
    rows = list(ReceivedProductionLine.objects.filter(sheet_id__in=[s.pk for s in documents], active=True)
                .select_related('registration', 'batch').order_by('line_no','id'))
    by_batch = defaultdict(list)
    links = list(ProductionIntegratedExecution.objects.filter(batch_id__in=[row.batch_id for row in rows if row.batch_id])
                 .values_list('task_id','batch_id'))
    task_rows = {r['id']:r for r in task_list.facts(ctx, {}, plan, task_ids=[pk for pk, _ in links])}
    for pk, batch_id in links:
        if str(pk) in task_rows:
            by_batch[batch_id].append(task_rows[str(pk)])
    grouped = defaultdict(dict)
    for row in rows:
        grouped[str(row.sheet_id)][row.pk] = (row, by_batch[row.batch_id])
    return grouped


def summarize(ctx, documents, plan):
    from ..workshops.aps.sheet_list import summary
    grouped = facts(ctx, documents, plan)
    result = []
    for sheet in documents:
        lines = grouped[str(sheet.pk)]
        stats = summary({pk:(date.fromisoformat(row.payload['dueDate']),tasks) for pk,(row,tasks) in lines.items()})
        pending = sum(not row.batch_id or is_deferred(row) for row,_ in lines.values())
        mapping = sum(bool(row.registration_id and row.registration.status != 'sent') for row,_ in lines.values())
        result.append({**header(sheet), **stats, 'preparationState': 'pending' if pending else 'mapping' if mapping else 'ready',
                       'pendingPreparationCount': pending, 'pendingRegistrationCount': mapping})
    return result


def detail(ctx, sheet, plan):
    from ..material_availability import received_requirements
    grouped = facts(ctx, [sheet], plan)[str(sheet.pk)]
    from ..production_bridge.models import ProductionIntegratedExecution
    requirement_tasks = {str(r.task_id): r.task for r in ProductionIntegratedExecution.objects.filter(
        batch_id__in=[row.batch_id for row, _ in grouped.values() if row.batch_id]).select_related('task__workshop')}
    hydrated = {r['id']:r for r in task_list.hydrate(ctx, [task for _,tasks in grouped.values() for task in tasks])}
    lines = []
    for pk,(row,tasks) in grouped.items():
        raw = row.payload
        lines.append({'id': str(pk), 'sourceLineId': str(row.source_line_id), 'lineNo': row.line_no,
            'levelPath': raw['levelPath'], 'itemCode': raw['item']['code'], 'itemName': raw['item']['name'],
            'model': raw['item'].get('model',''), 'unit': raw['item']['unit'], 'quantity': raw['quantity'],
            'arrivalDate': raw['arrivalDate'], 'productionNumber': raw['productionNumber'], 'dueDate': raw['dueDate'],
            'remark': raw['remark'], 'canPrepare': (not row.batch_id or is_deferred(row)) and row.dispatch.status == 'received',
            'preparationPending': is_deferred(row),
            'preparationState': 'pending' if not row.batch_id else 'deferred' if is_deferred(row) else 'ready' if row.registration and row.registration.status=='sent' else 'mapping',
            'registrationError': row.registration.error if row.registration_id else '',
            'materialRequirements': received_requirements(row, requirement_tasks),
            'executions': [hydrated[task['id']] for task in tasks]})
    return {**summarize(ctx,[sheet],plan)[0], 'lines': lines, **{k:sheet.header[k] for k in ('taskType','purposes','notes')}}
