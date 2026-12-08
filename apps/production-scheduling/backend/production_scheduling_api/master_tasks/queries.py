"""Whole-product summaries from frozen demands and distinct execution outputs."""
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from django.db.models import Count
from django.shortcuts import get_object_or_404
from ..shared.errors import require
from ..workshops.models import WarehouseCollaboration, ProductionHandoff
from ..workshops.aps import task_list, sheet_list
from .models import ProductionMasterTask, ProductionMasterSheetLine, ProductionMasterExecution
from .queryset import selected, ordered

ZERO = Decimal(0)


def text(value):
    return format(value, '.6f') if value is not None else None


def admitted(ids):
    result = defaultdict(lambda: ZERO)
    received_batches = set()
    for master, key, raw, batch in ProductionMasterSheetLine.objects.filter(master_id__in=ids, line__active=True).values_list(
            'master_id', 'demand_key', 'line__payload', 'line__batch_id'):
        result[master, key] += Decimal(raw['quantity'])
        if batch: received_batches.add(batch)
    seen = set()
    for master, key, output, batch, amount in ProductionMasterExecution.objects.filter(master_id__in=ids, batch__status='active').exclude(task__status='cancelled').values_list(
            'master_id', 'demand_key', 'output_key', 'batch_id', 'task__quantity'):
        if batch not in received_batches and output not in seen:
            result[master, key] += amount; seen.add(output)
    return result


def summaries(ctx, masters, plan=None):
    ids = [m.pk for m in masters]
    if not ids: return []
    demands, lines, links = defaultdict(list), defaultdict(list), defaultdict(list)
    for m in masters:
        # The page query prefetches requirements, never a full task graph.
        demands[m.pk] = [d for d in m.demands.all() if d.active]
    for link in ProductionMasterSheetLine.objects.filter(master_id__in=ids, line__active=True).select_related('line__sheet', 'line__dispatch', 'line__registration'):
        lines[link.master_id].append(link)
    relations = list(ProductionMasterExecution.objects.filter(master_id__in=ids, batch__status='active').exclude(task__status='cancelled').select_related('task__workshop'))
    facts = {row['id']: row for row in task_list.facts(ctx, {}, plan, task_ids=[r.task_id for r in relations])}
    for relation in relations:
        if str(relation.task_id) in facts: links[relation.master_id].append(relation)
    accepted = set(ProductionHandoff.objects.filter(task_id__in=[r.task_id for r in relations], decision='accept').values_list('task_id', 'cycle'))
    warehouse = defaultdict(list)
    for task_id, status, snapshot, kind in WarehouseCollaboration.objects.filter(task_id__in=[r.task_id for r in relations]).values_list('task_id', 'status', 'warehouse_snapshot', 'kind'):
        if status not in ('cancelled', 'void'): warehouse[task_id].append((kind, snapshot))
    commitments = admitted(ids)
    result = []
    for master in masters:
        own = links[master.pk]; tasks = {str(r.task_id): facts[str(r.task_id)] for r in own}
        missing_lines = [line for line in lines[master.pk] if not line.line.batch_id]
        # Requirements without received sheets remain visible as unissued demand.
        unmet = [d for d in demands[master.pk] if commitments[master.pk, d.source_key] < d.quantity]
        projection = sheet_list.summary({str(r.task_id): (master.due_date, [tasks[str(r.task_id)]]) for r in own})
        pending = len(missing_lines) + len(unmet)
        if pending:
            if projection['scheduleState'] == 'full': projection['scheduleState'] = 'partial'
            if projection['locked'] == 'true': projection['locked'] = 'partial'
            if projection['remainingHours'] is not None: projection['remainingHours'] = None
            projection['riskDetails'].append({'code': 'execution', 'count': pending})
        if not own:
            projection['remainingHours'] = None
        if master.snapshot.get('blockers') or not master.source_version:
            projection['riskDetails'].append({'code': 'source', 'count': max(1, len(master.snapshot.get('blockers', [])))})
        outputs = defaultdict(list)
        final_keys = {d.source_key for d in demands[master.pk] if d.final_output}
        for relation in own:
            if relation.demand_key in final_keys: outputs[relation.output_key].append(relation)
        produced, stored = ZERO, ZERO
        basis_ready = master.source_version > 0 and bool(final_keys) and master.required_quantity is not None and sum(
            (d.quantity for d in demands[master.pk] if d.final_output), ZERO) >= master.required_quantity
        warehouse_known = basis_ready and bool(outputs)
        for chain in outputs.values():
            terminal = [r for r in chain if not any(other.task.predecessor_id == r.task_id for other in chain)]
            if len(terminal) != 1:
                basis_ready = warehouse_known = False; continue
            if any(r.task.status != 'handed_off' or (r.task_id, r.task.cycle) not in accepted for r in chain):
                output = ZERO
            else: output = min(min(r.task.handed_quantity, r.task.quantity) for r in chain)
            produced += output
            kind = 'production_receipt' if terminal[0].task.production_line_id else 'finished_receipt'
            receipts = [s for k, s in warehouse[terminal[0].task_id] if k == kind]
            values = [s.get('facts', {}).get('postedQuantity') for s in receipts]
            try:
                values = [Decimal(str(value)) for value in values]
                verified = bool(values) and all(value.is_finite() and value >= 0 for value in values)
            except (InvalidOperation, ValueError, TypeError): verified = False
            if not verified: warehouse_known = False
            else:
                # One collaboration per execution/kind; only its admitted output is counted.
                stored += min(terminal[0].task.quantity, sum(values, ZERO))
        produced = produced if basis_ready else None
        stored = stored if warehouse_known else None
        amount = master.required_quantity
        done = bool(amount is not None and amount > 0 and produced is not None and produced >= amount)
        started = any(t['executionState'] != 'pending' for t in tasks.values())
        shops = defaultdict(list)
        for row in tasks.values(): shops[row['workshop']].append(row)
        workshop_progress = [{'workshop': code, 'taskCount': len(rows),
                              'sourceDemandCount': len({r.demand_key for r in own if r.task.workshop.code == code}),
                              'completedTaskCount': sum(r['executionState'] == 'done' for r in rows),
                              'riskDetails': [{'code': key, 'count': count} for key, count in sorted(Counter(
                                  risk['code'] for row in rows for risk in row['riskDetails']).items())]}
                             for code, rows in sorted(shops.items())]
        received = bool(lines[master.pk] or own)
        all_issued = bool(master.source_version and demands[master.pk] and not unmet)
        source = {'sourceApp': master.source_app, 'sourceLedgerId': str(master.source_ledger_id),
                  'sourceOrderId': str(master.source_order_id), 'sourceProductId': str(master.source_product_id),
                  'sourceRevision': str(master.source_version)}
        result.append({**projection, 'id': str(master.pk), 'kind': 'master', 'source': source,
            'orderId': str(master.source_order_id), 'orderNumber': master.order_number, 'contractName': master.contract_name,
            'productCode': master.product_code, 'productName': master.product_name, 'productModel': master.product_model,
            'unit': master.unit, 'requiredQuantity': text(amount), 'producedQuantity': text(produced), 'storedQuantity': text(stored),
            'productionPercent': min(100, int(produced * 100 / amount)) if amount and produced is not None else None,
            'executionState': 'done' if done else 'running' if started else 'pending',
            'issueState': 'full' if all_issued else 'partial' if received else 'none',
            'completionBasis': 'ready' if basis_ready else 'pending', 'sourceState': 'confirmed' if master.source_version else 'pending',
            'due': master.due_date, 'confirmedAt': master.confirmed_at, 'workshops': workshop_progress,
            'sheetCount': len({l.line.sheet_id for l in lines[master.pk]}), 'pendingDemandCount': len(unmet),
            'pendingPreparationCount': len(missing_lines), 'blockers': master.snapshot.get('blockers', []),
            'owner': master.snapshot.get('owner', {}), 'deliveryState': master.snapshot.get('deliveryState'),
            'version': str(master.row_version)})
    return result


def page(ctx, data, plan):
    ctx.require_business()
    query = selected(data, plan)
    total = query.count(); size = data['pageSize']; pages = max(1, (total + size - 1) // size)
    number = min(data['page'], pages)
    masters = list(ordered(query, data).prefetch_related('demands')[(number-1)*size:number*size])
    rows = summaries(ctx, masters, plan)
    on_page = Counter(row['orderId'] for row in rows)
    counts = {str(order): count for order, count in query.filter(source_order_id__in=on_page).order_by().values_list('source_order_id').annotate(total=Count('pk'))}
    return {'items': rows, 'total': total, 'page': number, 'pageSize': size, 'totalPages': pages,
            'groupMeta': [{'id': key, 'total': counts[key], 'pageCount': count} for key, count in on_page.items()]}


def detail(ctx, pk, data, plan):
    ctx.require_business()
    master = get_object_or_404(ProductionMasterTask.objects.prefetch_related('demands'), pk=pk, active=True)
    row = summaries(ctx, [master], plan)[0]
    from ..task_handoff import queries as received
    sources = {kind: sheet_list.sheets(ctx, kind, {}).filter(**{
        'lines__issued_executions__task__master_link__master_id' if kind == 'production' else
        'lines__workshop_tasks__master_link__master_id': master.pk}).distinct() for kind in sheet_list.KINDS}
    sources.update({'received-'+kind: received.sheets(ctx, kind, {}).filter(lines__master_link__master=master, lines__active=True).distinct()
                    for kind in sheet_list.KINDS})
    sheets = sheet_list.issued_page(ctx, {**data, 'sort':'sequence'}, plan, sources)
    commitments = admitted([master.pk])
    return {**row, 'demands': [{'id': str(d.pk), 'key': d.source_key, 'kind': d.kind, 'quantity': text(d.quantity),
                              'item': d.item, 'finalOutput': d.final_output,
                              'receivedQuantity': text(commitments[master.pk, d.source_key])} for d in master.demands.all() if d.active],
            'sheets': sheets,
            'history': history(master)}


def history(master):
    rows = list(master.revisions.order_by('-source_version').values('source_version', 'created_at', 'created_by_user_id', 'snapshot')[:51])
    result = []
    names = {'requiredQuantity': '内部生产需求', 'productDueDate': '产品交期', 'demands': '制造／装配需求', 'owner': '负责人', 'active': '需求范围', 'withdrawn': '来源撤回', 'deliveryState': '投递状态', 'blockers': '阻塞原因'}
    for index, row in enumerate(rows[:50]):
        old = rows[index+1]['snapshot'] if index+1 < len(rows) else {}
        result.append({key: value for key, value in row.items() if key != 'snapshot'} | {
            'changes': [name for key, name in names.items() if (key in row['snapshot']) != (key in old) or row['snapshot'].get(key) != old.get(key)]})
    return result
