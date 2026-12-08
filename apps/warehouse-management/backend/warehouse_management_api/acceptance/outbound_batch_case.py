"""Isolated, append-only fixtures for the real outbound batch browser suite."""
from django.db import transaction
from django.utils import timezone

from .batch_case import initialize_batch_case
from ..application.errors import DomainError
from ..source_documents.models import ProductionTask, SalesRequest
from ..source_documents.services.snapshots import load_source_snapshot


@transaction.atomic
def initialize_outbound_batch_case(company, actor, case_id, apply=False):
    result = initialize_batch_case(company, actor, case_id, apply=apply)
    today = timezone.localdate().isoformat()
    result['production'], result['sales'] = [], []
    for kind, model, field in (('production', ProductionTask, 'task_no'), ('sales', SalesRequest, 'request_no')):
        for index in range(2):
            number = f"{result['prefix']}-OB-{kind}-{index}"
            source = model.objects.filter(company=company, **{field: number}).first()
            if source and source.source_document_id != result['marker']:
                raise DomainError('验收来源标识冲突，未覆盖已有记录', code='ACCEPTANCE_CONFLICT')
            if source is None and apply:
                base = {'companyId': str(company.pk), 'sourceDocumentId': result['marker'],
                        'sourceValid': True, 'note': result['marker']}
                line = {'sourceLineId': '1', 'materialId': result['materials'][0]['id']}
                if kind == 'production':
                    data = {**base, 'taskNo': number, 'taskDate': today, 'dueDate': today,
                            'sourceDocumentStatus': '已下达', 'workshopName': '批量出库验收车间',
                            'lines': [{**line, 'plannedQuantity': '1'}],
                            'feedingLines': [{**line, 'plannedQuantity': '0.000004'}]}
                else:
                    base.pop('note')
                    data = {**base, 'requestNo': number, 'salesOrderNo': number, 'requestDate': today,
                            'customerName': '批量出库验收客户', 'currentApprovalStatus': '已通过',
                            'approval': {'status': '已通过', 'approverName': '本地验收审批', 'opinion': result['marker']},
                            'lines': [{**line, 'requestedQuantity': '0.000001'}],
                            'deliveryPushes': [{'pushNo': number + '-P', 'pushedAt': timezone.now().isoformat(),
                                                'lines': [{'sourceLineId': '1', 'quantity': '0.000001'}]}]}
                source = load_source_snapshot(kind, data, actor=actor)
            row = {'id': str(source.pk) if source else None, 'number': number}
            if kind == 'sales' and source:
                row['outboundId'] = str(source.delivery_pushes.get().outbound_order.pk)
            result[kind].append(row)
    return result
