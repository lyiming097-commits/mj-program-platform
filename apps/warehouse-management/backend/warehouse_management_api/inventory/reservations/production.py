"""Bridge confirmed material holds to real production requisitions.

Company -> production task -> requisition -> balance is the write lock order.
Association never releases a hold; only physical issue consumes it.
"""
from decimal import Decimal
from django.db import transaction
from django.db.models import F, Sum
from django.utils import timezone
from ...application.common import creator, record_event
from ...application.contracts import document_no
from ...application.errors import DomainError
from ...companies.scope import get_company
from ...operations.models import ProductionRequisition, ProductionRequisitionLine, ProductionRequisitionEvent
from ...source_documents.models import ProductionTask
from ...source_documents.eligibility import production_task_allows_feeding
from .models import StockReservationAllocation, ReservationRequisitionBinding
from .allocation import event

ZERO = Decimal('0')


def bindings_for(line):
    return ReservationRequisitionBinding.objects.filter(requisition_line=line).select_related('allocation__reservation__command')


def credit(line):
    from .readiness import require_ready
    require_ready(line.requisition)
    return sum((min(link.remaining, link.allocation.held_quantity) for link in bindings_for(line)), ZERO)


def consume_issue(balance, source_line, quantity, actor):
    line = source_line.production_requisition_line
    links = list(bindings_for(line).select_for_update(of=('self',)).order_by('pk'))
    if not links:
        if line.requisition.procurement_generated:
            raise DomainError('领料尚未关联有效材料预留', code='RESERVATION_MISMATCH', status_code=409)
        return ZERO
    if quantity > credit(line) or balance.pk != line.balance_id:
        raise DomainError('实领超过本单材料预留或批次已变化', code='RESERVATION_MISMATCH', status_code=409)
    remaining = quantity
    for link in links:
        used = min(remaining, link.remaining)
        if not used:
            continue
        allocation = StockReservationAllocation.objects.select_for_update().get(pk=link.allocation_id)
        if allocation.balance_id != balance.pk or used > allocation.held_quantity:
            raise DomainError('材料预留已变化，请重新核对', code='RESERVATION_MISMATCH', status_code=409)
        allocation.held_quantity -= used
        allocation.consumed_quantity += used
        allocation.save(update_fields=['held_quantity', 'consumed_quantity'])
        link.consumed_quantity += used
        link.save(update_fields=['consumed_quantity'])
        event(allocation.reservation, actor, 'production-issue', allocation, used)
        remaining -= used
    return quantity


def release_bindings(allocation):
    for link in allocation.requisition_bindings.select_for_update().select_related('requisition_line__requisition'):
        if link.remaining:
            link.released_quantity += link.remaining
            link.save(update_fields=['released_quantity'])
            line = link.requisition_line
            line.prepared_quantity = line.actual_issued_quantity
            line.unissued_reason = '原材料预留已取消或替换，等待有效预留'
            line.save(update_fields=['prepared_quantity', 'unissued_reason', 'updated_at'])
            doc = line.requisition
            doc.status = '待补领' if doc.lines.filter(actual_issued_quantity__gt=0).exists() else '草稿'
            doc.revision = F('revision') + 1
            doc.save(update_fields=['status', 'revision', 'updated_at'])


def _valid_allocations(task, feeding):
    basis = feeding.reservation_basis
    if not basis:
        return StockReservationAllocation.objects.none()
    return StockReservationAllocation.objects.filter(
        reservation__ledger_id=basis['ledgerId'], reservation__company_id=task.company_id,
        reservation__task_id=basis['taskId'], reservation__product_id=basis['productId'],
        reservation__split_key=basis.get('splitKey', ''), reservation__owner_key=basis['ownerKey'],
        reservation__source_signature=basis['sourceSignature'], reservation__purpose='production',
        reservation__status='active', reservation__command__status='confirmed',
        reservation__cancel_requested=False, reservation__frozen_by__isnull=True,
        transfer_line__isnull=True, outbound_line__isnull=True, held_quantity__gt=0,
        balance__material_id=feeding.material_id, balance__warehouse__company_id=task.company_id,
        balance__material__unit=feeding.unit,
    ).select_related('balance__warehouse', 'reservation').order_by('reservation__created_at', 'balance__lot__received_date', 'pk')


@transaction.atomic
def reconcile_task(task_id, actor):
    initial = ProductionTask.objects.get(pk=task_id)
    get_company(initial.company_id, required=True, active=True, lock=True)
    task = ProductionTask.objects.select_for_update().get(pk=task_id)
    if not production_task_allows_feeding(task):
        return
    for feeding in task.feeding_lines.exclude(reservation_basis={}):
        # Every binding, including already consumed or legacy issue, owns a quota.
        from ...source_documents.selectors.progress import line_progress
        issued = Decimal(line_progress('production_feeding', feeding.pk)['received'])
        links = ReservationRequisitionBinding.objects.filter(requisition_line__feeding_line=feeding)
        assigned = sum((link.remaining for link in links), ZERO)
        remaining = max(ZERO, feeding.planned_quantity - issued - assigned)
        for allocation in _valid_allocations(task, feeding):
            occupied = sum((x.remaining for x in allocation.requisition_bindings.all()), ZERO)
            quantity = min(remaining, max(ZERO, allocation.held_quantity - occupied))
            if not quantity:
                continue
            balance = allocation.balance
            doc = ProductionRequisition.objects.select_for_update().filter(production_task=task,
                warehouse=balance.warehouse, procurement_generated=True, status='草稿').order_by('pk').first()
            if doc is None:
                doc = ProductionRequisition.objects.create(production_task=task, warehouse=balance.warehouse,
                    procurement_generated=True, requisition_no=document_no('LL'), requisition_date=timezone.localdate(),
                    source_revision=task.revision, note='采购 BOM 材料预留 · ' + task.task_no, **creator(actor))
            line = doc.lines.filter(feeding_line=feeding, balance=balance).first()
            if line is None:
                line = ProductionRequisitionLine.objects.create(requisition=doc, feeding_line=feeding, balance=balance,
                    line_no=max(doc.lines.values_list('line_no', flat=True), default=0) + 1,
                    source_line_id=f'{feeding.source_line_id}:{balance.pk}', requested_quantity=feeding.planned_quantity)
            link, created = ReservationRequisitionBinding.objects.get_or_create(allocation=allocation,
                requisition_line=line, defaults={'quantity':quantity})
            if not created:
                link.quantity += quantity
                link.save(update_fields=['quantity'])
            line.prepared_quantity += quantity
            line.save(update_fields=['prepared_quantity', 'updated_at'])
            doc.revision += 1
            doc.save(update_fields=['revision', 'updated_at'])
            event(allocation.reservation, actor, 'bind-production', allocation, quantity, doc.requisition_no)
            record_event(ProductionRequisitionEvent, 'requisition', doc, actor,
                '材料预留关联真实生产任务，等待仓库确认备货和实领；库存未扣减', after=doc.status)
            remaining -= quantity
            if remaining <= 0:
                break


def reconcile_all(actor, *, company_id=None):
    tasks = ProductionTask.objects.filter(feeding_lines__reservation_basis__ownerKey__startswith='bom:', company__status='启用')
    if company_id is not None:
        tasks = tasks.filter(company_id=company_id)
    for task in tasks.distinct().order_by('released_date', 'procurementproductionbinding__feeding_snapshot__issuedAt', 'created_at', 'pk'):
        reconcile_task(task.pk, actor)
