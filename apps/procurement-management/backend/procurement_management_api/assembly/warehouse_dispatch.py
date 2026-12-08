"""Publish issued assembly lines as production receipts, independently of scheduling."""
from decimal import Decimal

from ..audit.services import log
from ..shared.errors import require
from ..shared.services import check_version, touch
from ..workshops.models import WorkshopTask
from ..workshops.receipt_progress import ASSEMBLY_ISSUED, publications


def tasks(sheet):
    return list(WorkshopTask.objects.filter(assembly_line__sheet=sheet).select_related(
        'assembly_line__target__task_product', 'workshop', 'procurement_task').prefetch_related(
        'warehouse_requests', 'reports', 'handoffs').order_by('assembly_line_id'))


def blocked_reason(task):
    if task.status == 'cancelled' or not task.issued_at:
        return '装配明细未有效下发'
    if publications(task):
        return '该明细已关联仓储来源'
    if (task.completed_quantity or task.handed_quantity or any(Decimal(x) for x in task.operation_totals)
            or list(task.reports.all()) or list(task.handoffs.all())):
        return '该明细已有车间执行记录，请继续原车间交接链路'
    return ''


def projection(sheet):
    rows = tasks(sheet) if sheet.status == 'issued' else []
    lines = []
    for task in rows:
        row = next(iter(publications(task)), None)
        facts = row.warehouse_snapshot.get('facts', {}) if row else {}
        lines.append({'lineId': str(task.assembly_line_id), 'taskId': str(task.pk),
            'itemName': task.item_name, 'quantity': str(task.quantity), 'unit': task.unit,
            'receiptBasis': row.receipt_basis if row else None,
            'status': row.status if row else 'not_published', 'error': row.sync_error if row else '',
            'blockedReason': blocked_reason(task),
            **{key: facts.get(key, '0') for key in ('registeredQuantity', 'receivedQuantity', 'postedQuantity')}})
    eligible = sum(not row['blockedReason'] for row in lines)
    return {'canDispatch': bool(eligible), 'eligibleCount': eligible, 'lines': lines,
            'blockedReason': '' if eligible else '请先下发装配任务单' if sheet.status != 'issued' else
                '装配明细已下推或已有车间执行记录，请查看各明细状态'}


def prepare(ctx, sheet):
    ctx.require_business()
    require(sheet.ledger.enabled, '账套已停用，不能下推仓库', status=409)
    require(sheet.status == 'issued', '请先下发装配任务单', status=409)
    from ..access.permissions import require_task_writer
    require_task_writer(ctx, sheet.task)
    from ..warehouse_sync.reservations.bindings import read_binding
    return read_binding(sheet.ledger_id)


def dispatch(ctx, sheet, data, *, binding):
    from .services import require_editor, detail
    from ..workshops.warehouse import publish_receipt
    require_editor(ctx, sheet.task)
    require(sheet.ledger.enabled, '账套已停用，不能下推仓库', status=409)
    check_version(sheet, data['expectedVersion'])
    require(sheet.status == 'issued', '请先下发装配任务单', status=409)
    rows = tasks(sheet)
    eligible = [task for task in rows if not blocked_reason(task)]
    # A new command after a successful publication is also safe to repeat.
    require(eligible or any(publications(task) for task in rows),
            '没有可直接下推的装配明细，请继续原车间交接链路', status=409)
    for task in eligible:
        publish_receipt(ctx, task, binding=binding, receipt_basis=ASSEMBLY_ISSUED)
    if eligible:
        touch(sheet, ctx)
        log(ctx, sheet, 'assembly_warehouse_dispatch', {'taskIds': [str(task.pk) for task in eligible]})
    return detail(sheet)
