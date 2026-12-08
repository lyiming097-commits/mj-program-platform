"""Read-only durable feeding publications, independent of receipt publication."""
from uuid import UUID
from django.core import signing
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework.response import Response
from ..shared.errors import require
from .feeding_models import ProductionFeedingPublication


def payload(row):
    task = row.task
    lines = list(task.feeding_lines.filter(quantity__gt=0).select_related('plan__owner'))
    active = bool(row.ledger.enabled and task.issued_at and task.status != 'cancelled'
        and task.procurement_task.status not in ('cancelled', 'closed', 'archived')
        and (not task.external_batch_id or task.external_execution.batch.status not in ('cancelling','cancelled'))
        and all(x.plan.owner_id and x.plan.owner.status == 'active' and x.plan.owner.source_signature == x.plan.source_signature
            and str(x.plan.owner.facts.get('companyId') or '') == row.company_id
            and not x.plan.owner.facts.get('cancelRequested') and not x.plan.owner.facts.get('frozenByCommandId') for x in lines))
    return {'id':str(task.pk), 'ledgerId':str(row.ledger_id), 'companyId':row.company_id,
        'number':f'SC-{task.pk.hex}', 'orderNumber':task.procurement_task.number,
        'workshopId':str(task.workshop_id), 'workshopName':task.workshop.name,
        'taskDate':timezone.localtime(task.issued_at).date().isoformat(),
        'issuedAt':task.issued_at.isoformat(),
        'dueDate':task.required_date.isoformat() if task.required_date else timezone.localtime(task.issued_at).date().isoformat(),
        'active':active, 'disabledReason':'' if active else '生产任务或材料计划已失效',
        'revision':1, 'feedingRevision':str(row.row_version), 'publicationVersion':str(task.row_version),
        'quantity':str(task.quantity), 'qualifiedQuantity':'0', 'item':row.source_snapshot,
        'splitKey':lines[0].plan.bom_line.run.split_key if lines else '', 'publishedAt':row.created_at.isoformat(),
        'feedingLines':[{'id':str(x.pk), 'quantity':str(x.quantity), 'item':x.plan.source_snapshot,
            'reservationBasis':{'ledgerId':str(row.ledger_id), 'companyId':row.company_id,
                'ownerKey':x.plan.owner.owner_key, 'taskId':str(x.plan.owner.task_id),
                'productId':str(x.plan.owner.product_id), 'splitKey':x.plan.owner.split_key,
                'sourceSignature':x.plan.source_signature}} for x in lines if x.plan.owner_id]}


def response(request, pk=None):
    rows = ProductionFeedingPublication.objects.select_related('task__workshop', 'task__procurement_task', 'ledger')
    if pk:
        row = rows.filter(task_id=pk).first()
        require(row is not None, '生产领料来源不存在', status=404)
        return Response({'ok':True, 'item':payload(row)})
    try:
        size = int(request.query_params.get('limit', 200))
        require(1 <= size <= 500, '分页大小须在1至500之间')
        cursor = request.query_params.get('cursor')
        window = signing.loads(cursor, salt='production-feeding-v1') if cursor else {
            'ledger':request.query_params.get('ledgerId'), 'after':None,
            'until':request.query_params.get('syncUntil') or timezone.now().isoformat()}
        UUID(str(window['ledger']))
        until = parse_datetime(window['until'])
        require(until and timezone.is_aware(until), '同步窗口无效')
        rows = rows.filter(ledger_id=window['ledger'], created_at__lte=until)
        if window['after']:
            issued, ident = window['after']
            rows = rows.filter(Q(task__issued_at__gt=issued) | Q(task__issued_at=issued, pk__gt=ident))
        result = list(rows.order_by('task__issued_at', 'pk')[:size+1])
        more, result = len(result) > size, result[:size]
        next_cursor = None
        if more:
            window['after'] = [result[-1].task.issued_at.isoformat(), str(result[-1].pk)]
            next_cursor = signing.dumps(window, salt='production-feeding-v1')
        return Response({'ok':True, 'items':[payload(x) for x in result], 'syncUntil':window['until'], 'nextCursor':next_cursor})
    except (ValueError, TypeError, KeyError, signing.BadSignature):
        require(False, '生产领料来源同步参数无效')
