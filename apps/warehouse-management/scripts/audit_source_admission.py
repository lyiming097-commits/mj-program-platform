"""Run via manage.py shell stdin; inspect development facts in a read-only transaction."""
import json
from collections import Counter

from django.db import connection, transaction
from django.utils import timezone

from warehouse_management_api.source_documents.models import PurchaseOrder, OutsourcedOrder, ProductionTask, SalesRequest
from warehouse_management_api.source_documents.eligibility import source_issue, receipt_source_issue
from warehouse_management_api.source_documents.selectors.admission import with_admission_facts, source_directions
from warehouse_management_api.operations.models import InboundOrder


def audit_sources():
    report = {'auditedAt':timezone.now().isoformat(), 'readOnly':True, 'sources':{}, 'pendingReceipts':{}}
    for kind, model, number_field in (
        ('purchase', PurchaseOrder, 'document_no'), ('outsourced', OutsourcedOrder, 'document_no'),
        ('production', ProductionTask, 'task_no'), ('sales', SalesRequest, 'request_no'),
    ):
        counts, examples = Counter(), []
        for source in with_admission_facts(model.objects.select_related('company')).order_by('pk').iterator():
            counts['total'] += 1
            issue = source_issue(source)
            if not issue:
                counts['upstreamEligible'] += 1
                continue
            history = [direction for direction in source_directions(model)
                       if getattr(source, '_warehouse_history_'+direction)]
            counts['blockedWithHistory' if history else 'hiddenWithoutHistory'] += 1
            counts[issue[0]] += 1
            if len(examples) < 100:
                examples.append({'id':str(source.pk), 'number':getattr(source, number_field),
                    'companyId':str(source.company_id), 'companyCode':source.company.code,
                    'reasonCode':issue[0], 'reason':issue[1], 'historyDirections':history,
                    'isAcceptanceData':str(getattr(source, 'note', '')).startswith('warehouse-acceptance:')
                        or str(getattr(source, number_field)).startswith('AC-')})
        report['sources'][kind] = {'counts':dict(counts), 'examples':examples, 'exampleLimit':100}
    counts, examples = Counter(), []
    query = InboundOrder.objects.filter(stock_posted=False).select_related('purchase_order', 'production_task', 'outsourced_order')
    for doc in query.order_by('pk').iterator():
        counts['total'] += 1
        issue = receipt_source_issue(doc)
        if not issue:
            continue
        counts[issue[0]] += 1
        if len(examples) < 100:
            examples.append({'id':str(doc.pk), 'number':doc.document_no, 'companyId':str(doc.company_id),
                'type':doc.inbound_type, 'status':doc.status, 'reasonCode':issue[0], 'reason':issue[1],
                'isAcceptanceData':str(doc.note).startswith('warehouse-acceptance:')})
    report['pendingReceipts'] = {'counts':dict(counts), 'examples':examples, 'exampleLimit':100}
    return report


with transaction.atomic():
    if connection.vendor == 'postgresql':
        with connection.cursor() as cursor:
            cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
    print(json.dumps(audit_sources(), ensure_ascii=False, indent=2))
