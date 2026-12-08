"""Stable final-workshop sources; readiness is a fact, never a new document revision."""
from decimal import Decimal
from django.utils import timezone
from ..shared.errors import require
from .models import WarehouseCollaboration


def require_assembly_quota(task):
    from ..warehouse.finished_inbounds.allocations import allocated_quantity
    target = task.assembly_line.target
    other = WarehouseCollaboration.objects.filter(task__assembly_line__target=target).exclude(task=task)
    used = sum((x.quantity for x in other), Decimal(0))
    used += allocated_quantity(target.task_product, target.split_key)
    require(used + task.quantity <= target.required_quantity, '该产品额度已被其他生产来源或成品入库登记占用，请核对原下推单据', code='ASSEMBLY_QUOTA_EXCEEDED', status=409)


def payload(row):
    from .receipt_progress import receipt_limit
    task = row.task
    active = bool(row.ledger.enabled and task.issued_at and task.status != 'cancelled' and not task.successors.exists()
        and task.procurement_task.status not in ('cancelled', 'closed', 'archived'))
    return {'id':str(task.pk), 'ledgerId':str(row.ledger_id), 'companyId':row.company_id,
        'number':f'SC-{task.pk.hex}', 'orderNumber':task.procurement_task.number,
        'workshopId':str(task.workshop_id), 'workshopName':task.workshop.name,
        'taskDate':timezone.localtime(task.issued_at).date().isoformat(),
        'dueDate':task.required_date.isoformat() if task.required_date else timezone.localtime(task.issued_at).date().isoformat(),
        'active':active, 'disabledReason':'' if active else '生产来源已失效，请核对原任务',
        'revision':1, 'publicationVersion':str(task.row_version), 'quantity':str(row.quantity),
        'qualifiedQuantity':str(min(row.quantity, task.handed_quantity)),
        'receiptBasis':row.receipt_basis, 'receivableQuantity':str(receipt_limit(row)), 'item':row.source_snapshot,
        'splitKey':task.assembly_line.target.split_key if task.assembly_line_id else '',
        'publishedAt':row.created_at.isoformat()}
