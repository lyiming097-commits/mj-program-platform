"""Release task ownership of unused holds without releasing physical stock."""
from django.db import transaction
from django.db.models import F
from ...companies.scope import get_company
from ...source_documents.models import ProductionTask
from ...operations.models import ProductionRequisition
from .models import ReservationRequisitionBinding


@transaction.atomic
def release_task_bindings(task_id):
    company_id = ProductionTask.objects.values_list('company_id', flat=True).get(pk=task_id)
    get_company(company_id, required=True, lock=True)
    task = ProductionTask.objects.select_for_update().get(pk=task_id)
    for doc in ProductionRequisition.objects.select_for_update().filter(production_task=task, procurement_generated=True).order_by('pk'):
        links = ReservationRequisitionBinding.objects.select_for_update().filter(requisition_line__requisition=doc).order_by('pk')
        changed = False
        for link in links:
            if not link.remaining:
                continue
            link.released_quantity += link.remaining
            link.save(update_fields=['released_quantity'])
            line = link.requisition_line
            line.prepared_quantity = line.actual_issued_quantity
            line.unissued_reason = '生产投料来源已撤销，未实领材料保留库存预留'
            line.save(update_fields=['prepared_quantity', 'unissued_reason', 'updated_at'])
            changed = True
        if changed:
            doc.status = '待补领' if doc.lines.filter(actual_issued_quantity__gt=0).exists() else '已取消'
            doc.revision = F('revision') + 1
            doc.save(update_fields=['status', 'revision', 'updated_at'])
