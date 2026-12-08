"""Page-bound Gantt identities and dependencies; never infer links from item names."""
from collections import defaultdict
from datetime import date, timedelta
from django.db.models import Q
from . import queries as q, task_list
from ..production_sheets.models import ProductionSheetExecution


def enrich(ctx, rows, plan=None):
    if not rows:
        return rows
    ids = [row['id'] for row in rows]
    tasks = {str(x['id']): x for x in q.base(ctx).filter(pk__in=ids).values(
        'id', 'predecessor_id', 'plan_details', 'production_line__order__number',
        'assembly_line__production_number', 'assembly_line__sheet_id',
        'assembly_line__sheet__number', 'assembly_line__sheet__status',
        'assembly_line__sheet__issued_at', 'assembly_line_id')}
    refs = defaultdict(list)
    for link in ProductionSheetExecution.objects.filter(task_id__in=ids,
            line__sheet__issued_at__isnull=False).values(
            'task_id', 'line_id', 'line__sheet_id', 'line__sheet__number', 'line__production_number'):
        refs[str(link['task_id'])].append({'id': str(link['line__sheet_id']), 'kind': 'production',
            'number': link['line__sheet__number'], 'lineId': str(link['line_id']),
            'productionNumber': link['line__production_number']})
    predecessors = [x['predecessor_id'] for x in tasks.values() if x['predecessor_id']]
    neighbors = list(q.base(ctx).filter(Q(pk__in=predecessors) | Q(predecessor_id__in=ids)).values(
        'id', 'predecessor_id', 'workshop__code', 'item_name', 'plan_details'))
    overlays = {str(x.task_id): x for x in plan.items.filter(task_id__in=[x['id'] for x in neighbors])} if plan else {}
    by_id = {str(x['id']): x for x in neighbors}
    successors = defaultdict(list)
    for x in neighbors:
        successors[str(x['predecessor_id'])].append(x)

    def dependency(x, relation):
        override = overlays.get(str(x['id']))
        return {'id': str(x['id']), 'relation': relation, 'name': x['item_name'],
                'workshop': x['workshop__code'], 'workshopName': q.CODES[x['workshop__code']],
                'start': override.start.isoformat() if override and override.start else
                         None if override else x['plan_details'].get('plannedStart'),
                'end': override.end.isoformat() if override and override.end else
                       None if override else x['plan_details'].get('plannedEnd')}

    for row in rows:
        task = tasks[row['id']]
        if task['assembly_line__sheet__status'] == 'issued' and task['assembly_line__sheet__issued_at']:
            refs[row['id']].append({'id': str(task['assembly_line__sheet_id']), 'kind': 'assembly',
                'number': task['assembly_line__sheet__number'], 'lineId': str(task['assembly_line_id']),
                'productionNumber': task['assembly_line__production_number']})
        row['sheetRefs'] = sorted(refs[row['id']], key=lambda x: (x['number'], x['lineId']))
        row['taskNumber'] = task['assembly_line__production_number'] or task['production_line__order__number'] or ''
        row['materialReadyDate'] = task['plan_details'].get('materialReadyDate')
        predecessor = by_id.get(str(task['predecessor_id']))
        row['dependencies'] = ([dependency(predecessor, 'predecessor')] if predecessor else []) + [
            dependency(x, 'successor') for x in sorted(successors[row['id']], key=lambda x: str(x['id']))]
    return rows


def pool_page(ctx, data, plan=None):
    rows = [x for x in task_list.facts(ctx, data, plan) if task_list.matches(x, data)
            and x['scheduleState'] != 'full' and x['executionState'] == 'pending']
    rows.sort(key=lambda x: (x['due'] is None, x['due'] or '', x['sequence'], x['id']))
    if data['poolSort'] == 'priority_due':
        rows.sort(key=lambda x: -x['priority'])
    total, size = len(rows), data['pageSize']
    pages = max(1, (total + size - 1) // size)
    page = min(data['page'], pages)
    window = rows[(page-1)*size:page*size]
    return {'items': enrich(ctx, task_list.hydrate(ctx, window), plan), 'total': total,
            'page': page, 'pageSize': size, 'totalPages': pages,
            'planVersion': str(plan.row_version) if plan else None}


def calendar(ctx, data, plan=None):
    """One fact projection, complete day counts, one batch of preview details.

    Membership is per execution task, including continuation days. Counts never
    depend on page size or preview promotion; total counts each task only once.
    """
    start, end = q.window(data)
    rows = task_list.ordered([x for x in task_list.facts(ctx, {**data, '_calendarFocus': data.get('focusTaskId')}, plan)
                             if task_list.matches(x, data)], {'sort': 'calendar'})
    focus = next((x for x in rows if x['id'] == str(data.get('focusTaskId'))), None)
    days = {start + timedelta(days=i): {'date': start + timedelta(days=i), 'total': 0, 'taskIds': []}
            for i in range((end-start).days+1)}
    total = 0
    for row in rows:
        if row['workshop'] != data['workshop'] or not row['start'] or not row['end'] or row['start'] > end.isoformat() or row['end'] < start.isoformat():
            continue
        total += 1
        first, last = max(start, date.fromisoformat(row['start'])), min(end, date.fromisoformat(row['end']))
        current = first
        while current <= last:
            day = days[current]
            day['total'] += 1
            if len(day['taskIds']) < 5:
                day['taskIds'].append(row['id'])
            elif row is focus:
                day['taskIds'][-1] = row['id']
            current += timedelta(days=1)
    preview_ids = {task_id for day in days.values() for task_id in day['taskIds']}
    ids = set(preview_ids)
    if focus:
        ids.add(focus['id'])
    # Hydrate/enrich only the union, including an unscheduled/out-of-window focus.
    details = enrich(ctx, task_list.hydrate(ctx, [x for x in rows if x['id'] in ids]), plan)
    by_id = {x['id']: x for x in details}
    return {'start': start, 'end': end, 'total': total, 'days': list(days.values()),
            'items': [x for x in details if x['id'] in preview_ids],
            'planVersion': str(plan.row_version) if plan else None,
            'focusedTaskId': focus['id'] if focus else None,
            'focusedTask': by_id.get(focus['id']) if focus else None,
            'focusMissing': bool(data.get('focusTaskId')) and focus is None}
