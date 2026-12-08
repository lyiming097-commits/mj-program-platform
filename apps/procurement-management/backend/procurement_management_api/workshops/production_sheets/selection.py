"""One eligibility rule for batch compilation and its read-only projection."""
from ...shared.errors import require


def selection_reason(order, *, executed=False, claimed=False, completed=False):
    if claimed:
        return '该生产明细已排队下发、已接收或正在撤回。'
    if executed or completed:
        return '该生产明细已有执行或完工事实，请从原单据继续办理。'
    if (order.progress_authority == 'local' or order.external_revision is not None
            or order.progress_snapshot.get('demandDeliveryId')
            or not (order.status == 'draft'
                    or order.status == 'issued' and order.progress_authority == 'scheduling')):
        return '该生产来源不属于可编制的待下发明细。'
    return ''


def selected_sources(task, ids):
    from ...production.models import ProductionLine
    from ...task_handoff.models import ProductionSheetClaim
    from ..models import WorkshopTask
    require(ids and len(ids) == len(set(ids)), '请提供不重复的生产明细范围')
    rows = list(ProductionLine.objects.filter(pk__in=ids, ledger_id=task.ledger_id,
        order__ledger_id=task.ledger_id, order__task=task).select_related('order__disposition__bom_run_line'))
    require({row.pk for row in rows} == set(ids),
            '部分生产明细已失效或不属于当前任务，请关闭后刷新列表', code='PRODUCTION_SELECTION_CHANGED', status=409)
    executed = set(WorkshopTask.objects.filter(production_line_id__in=ids).exclude(
        status='cancelled').values_list('production_line_id', flat=True))
    claimed = set(ProductionSheetClaim.objects.filter(active=True,
        source_key__in=['production:' + str(pk) for pk in ids]).values_list('source_key', flat=True))
    for row in rows:
        reason = selection_reason(row.order, executed=row.pk in executed,
            claimed='production:' + str(row.pk) in claimed,
            completed=bool(row.manual_completed_quantity or row.completed_quantity or row.qualified_quantity))
        require(not reason, f'{row.item_code or row.item_name}：{reason}',
                code='PRODUCTION_SELECTION_CHANGED', status=409)
    return rows
