"""Saved production and outsourcing facts for each BOM material row."""
from decimal import Decimal

from ..bom.models import BomRunLine
from .production_workshops import workshop_source

ZERO = Decimal(0)


def material_executions(task, *, scope=None):
    from ..task_handoff.projection import production_dispatches
    dispatches = production_dispatches(task)
    result = []
    lines = BomRunLine.objects.filter(run__task_product__task=task).select_related('run').defer(
        'run__bom_source_snapshot').prefetch_related(
        'dispositions__production_drafts__lines__workshop_tasks__workshop',
        'dispositions__production_drafts__lines__workshop_tasks__reports',
        'dispositions__production_drafts__lines__workshop_tasks__handoffs',
        'dispositions__purchase_lines__order', 'dispositions__purchase_lines__warehouse_feedbacks')
    if scope is not None:
        product_id, split_key = scope
        lines = lines.filter(run__task_product_id=product_id, run__split_key=split_key)
    lines = list(lines)
    for line in lines:
        completed, records, statuses, workshops, production_ids, production_line_ids = ZERO, [], [], [], [], []
        production_sources = []
        execution_authorities = set()
        production_quantity, production_completed = ZERO, ZERO
        for disposition in line.dispositions.all():
            if disposition.action == 'production':
                for order in disposition.production_drafts.all():
                    if order.status == 'cancelled':
                        continue
                    production_ids.append(str(order.pk))
                    execution_authorities.add(order.progress_authority)
                    for output in order.lines.all():
                        production_line_ids.append(str(output.pk))
                        production_quantity += output.quantity
                        tasks = [row for row in output.workshop_tasks.all() if row.status != 'cancelled']
                        dispatch = dispatches.get(str(output.pk))
                        if dispatch and dispatch['active']:
                            execution_authorities.add('scheduling')
                        from ..production.progress import quantities
                        produced = quantities(output, tasks)[0]
                        production_sources.append(workshop_source(
                            order, output, tasks, produced, dispatch))
                        completed += produced
                        production_completed += produced
                        statuses += [row.status for row in tasks] or [order.status]
                        if output.manual_completed_quantity:
                            manual = output.manual_completion
                            records.append({'id': 'manual:'+str(output.pk),
                                'quantity': str(output.manual_completed_quantity),
                                'date': manual['registeredAt'], 'note': manual['note'],
                                'workshopName': '人工完工登记', 'operationName': '确认实际完工',
                                'workerName': manual['workerName'], 'kind': 'manual_completion',
                                'completedDate': manual['completedDate']})
                        for workshop in tasks:
                            workshops.append({'id': str(workshop.pk), 'productionOrderId': str(order.pk),
                                              'productionLineId': str(output.pk),
                                              'workshopCode': workshop.workshop.code,
                                              'workshopName': workshop.workshop.name, 'status': workshop.status,
                                              'operations': workshop.operations,
                                              'operationTotals': workshop.operation_totals,
                                              'completedQuantity': str(workshop.completed_quantity),
                                              'handedQuantity': str(workshop.handed_quantity),
                                              'cycle': workshop.cycle})
                            records += [{'id': str(row.pk), 'quantity': str(row.quantity),
                                         'date': row.created_at.isoformat(), 'note': row.note,
                                         'workshopName': workshop.workshop.name,
                                         'operationName': row.operation_name, 'workerName': row.worker_name,
                                         'cycle': row.cycle, 'currentCycle': workshop.cycle, 'kind': 'report'}
                                        for row in workshop.reports.all()]
                            records += [{'id': str(row.pk), 'quantity': str(row.quantity),
                                         'date': row.created_at.isoformat(), 'note': row.note,
                                         'workshopName': workshop.workshop.name,
                                         'operationName': '不合格返工' if row.decision == 'rework' else '交接完成',
                                         'workerName': row.recipient_name, 'cycle': row.cycle,
                                         'currentCycle': workshop.cycle, 'kind': 'handoff'}
                                        for row in workshop.handoffs.all()]
            elif disposition.action == 'outsource':
                for purchase in disposition.purchase_lines.all():
                    if purchase.order.status == 'cancelled':
                        continue
                    statuses.append(purchase.order.status)
                    for feedback in purchase.warehouse_feedbacks.all():
                        if not feedback.is_current:
                            continue
                        completed += feedback.qualified_quantity
                        records.append({'id': str(feedback.pk), 'quantity': str(feedback.qualified_quantity),
                                        'date': feedback.as_of.isoformat(), 'note': feedback.status})
        if scope is not None and not (production_ids or statuses or records):
            continue
        result.append({'lineId': str(line.pk), 'taskProductId': str(line.run.task_product_id),
                       'splitKey': line.run.split_key, 'sourceKey': line.source_level_path,
                       'itemId': str(line.item_id) if line.item_id else None,
                       'itemCode': line.item_code, 'itemName': line.item_name, 'unit': line.unit,
                       'productionQuantity': str(production_quantity),
                       'productionCompletedQuantity': str(production_completed),
                       'manualCompletedQuantity': str(sum((output.manual_completed_quantity
                           for disposition in line.dispositions.all() if disposition.action == 'production'
                           for order in disposition.production_drafts.all() if order.status != 'cancelled'
                           for output in order.lines.all()), ZERO)),
                       'completedQuantity': str(completed), 'workshops': workshops,
                       'productionOrderIds': production_ids,
                       'executionAuthority': 'scheduling' if 'scheduling' in execution_authorities else 'local',
                       'productionLineIds': production_line_ids,
                       'productionSources': production_sources,
                       'productionDispatches': [dispatches[ident] for ident in production_line_ids if ident in dispatches],
                       'statuses': statuses, 'records': sorted(records, key=lambda row: row['date'])})
    return result
