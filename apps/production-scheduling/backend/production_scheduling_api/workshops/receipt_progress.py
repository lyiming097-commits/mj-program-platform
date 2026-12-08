"""Read assembly receipt progress without manufacturing workshop execution facts."""
from decimal import Decimal

from ..shared.errors import require

HANDOFF = 'workshop_handoff'
ASSEMBLY_ISSUED = 'assembly_issued'


def publications(task):
    return list(task.warehouse_requests.all())


def direct_receipt(task):
    return next((row for row in publications(task) if row.receipt_basis == ASSEMBLY_ISSUED), None)


def receipt_limit(row):
    return row.quantity if row.receipt_basis == ASSEMBLY_ISSUED else min(row.quantity, row.task.handed_quantity)


def completed_quantity(task):
    row = direct_receipt(task) if task.assembly_line_id else None
    return min(row.quantity, Decimal(row.warehouse_snapshot.get('facts', {}).get('postedQuantity', '0'))) if row else task.completed_quantity


def execution_fields(task):
    row = direct_receipt(task) if task.assembly_line_id else None
    return {'receiptBasis': row.receipt_basis if row else HANDOFF,
            'effectiveCompletedQuantity': str(completed_quantity(task))}


def require_workshop_execution(task):
    require(not task.plan_details.get('preparationPending'), '请先在来源任务单补齐工艺与耗料工序；当前任务仅可人工排程',
            code='EXECUTION_PREPARATION_REQUIRED', status=409)
    require(not direct_receipt(task), '该装配明细已直接下推仓库，请在仓储办理生产入库，不能重复报工或交接',
            code='ASSEMBLY_WAREHOUSE_EXECUTION', status=409)
