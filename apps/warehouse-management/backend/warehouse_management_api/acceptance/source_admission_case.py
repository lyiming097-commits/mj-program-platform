"""Explicit local cases for hidden candidates, retained history and live revocation."""
from uuid import UUID, uuid4

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from ..application.errors import DomainError
from ..application.purchase_receipt import receive_purchase
from ..application.inbound_quality import inspect_receipt
from ..source_documents.models import PurchaseOrder
from ..master_data.models import Material
from ..source_documents.services.snapshots import load_source_snapshot
from .receiving_case import initialize_receiving_case


def _identity(case_id):
    if not settings.DEBUG:
        raise DomainError('验收命令只允许本地开发环境', code='LOCAL_ONLY')
    try:
        ident = UUID(case_id).hex
    except ValueError:
        raise DomainError('验收 case-id 必须为 UUID', code='INVALID_CASE_ID') from None
    return ident, 'warehouse-acceptance:e2e:'+ident


def _snapshot(source, approved):
    return {'companyId':str(source.company_id), 'documentNo':source.document_no,
        'sourceDocumentId':source.source_document_id, 'sourceValid':source.source_valid,
        'sourceApprovalFlag':approved, 'sourceClosedFlag':source.source_closed_flag,
        'revision':source.revision+1, 'supplierName':source.supplier_name,
        'orderDate':source.order_date.isoformat(), 'dueDate':source.due_date.isoformat(), 'note':source.note,
        'warehouseIds':[str(row.warehouse_id) for row in source.warehouse_scopes.all()],
        'lines':[{'sourceLineId':line.source_line_id, 'materialId':str(line.material_id),
                  'orderedQuantity':str(line.ordered_quantity), 'unitPrice':str(line.unit_price) if line.unit_price is not None else None}
                 for line in source.lines.all()]}


@transaction.atomic
def initialize_admission_case(company, actor, case_id, apply=False):
    ident, marker = _identity(case_id)
    result = initialize_receiving_case(company, actor, case_id, apply=apply)
    today = timezone.localdate().isoformat()
    for label in ('history', 'live'):
        number = f'AC-{ident}-{label}'
        source = PurchaseOrder.objects.filter(company=company, document_no=number).first()
        if source and source.note != marker:
            raise DomainError('验收编号已被使用，未覆盖已有数据', code='ACCEPTANCE_CONFLICT')
        if source is None and apply:
            material = Material.objects.filter( status='启用').order_by('pk').first()
            destination = result['destinations'][0]
            source = load_source_snapshot('purchase', {'companyId':str(company.pk), 'documentNo':number,
                'sourceDocumentId':marker, 'sourceValid':True, 'sourceApprovalFlag':True, 'note':marker,
                'supplierName':'来源准入验收供应商', 'orderDate':today, 'dueDate':today,
                'warehouseIds':[destination['warehouseId']],
                'lines':[{'sourceLineId':'1', 'materialId':str(material.pk), 'orderedQuantity':'3'}]}, actor=actor)
            if label == 'history':
                doc = receive_purchase(source.pk, {'companyId':str(company.pk), 'note':marker,
                    'lines':[{'lineId':str(source.lines.get().pk), 'quantity':'2', 'unitCost':'2.5000', **destination}]}, actor=actor, key=uuid4())[0]
                inspect_receipt(doc.pk, {'companyId':str(company.pk), 'key':str(uuid4()), 'version':doc.updated_at.isoformat(),
                    'lines':[{'id':str(doc.lines.get().pk), 'actualQuantity':'2',
                              'acceptedQuantity':'1', 'rejectedQuantity':'1',
                              'note':marker}]}, actor=actor)
                source = load_source_snapshot('purchase', _snapshot(source, False), actor=actor)
        row = {'id':str(source.pk) if source else None, 'number':number}
        if source and label == 'history':
            doc = source.inbound_orders_purchase_order_id.order_by('pk').first()
            row['receiptId'] = str(doc.pk) if doc else None
            row['receiptNo'] = doc.document_no if doc else None
        result[label] = row
    return result


@transaction.atomic
def withdraw_admission_case(company, actor, case_id, apply=False):
    ident, marker = _identity(case_id)
    source = PurchaseOrder.objects.filter(company=company, document_no=f'AC-{ident}-live', note=marker,
                                          source_document_id=marker).first()
    if source is None:
        raise DomainError('只允许撤回本命令创建的明确标识验收来源', code='ACCEPTANCE_REQUIRED')
    if apply and source.source_approval_flag is True:
        source = load_source_snapshot('purchase', _snapshot(source, False), actor=actor)
    return {'id':str(source.pk), 'number':source.document_no, 'preview':not apply}
