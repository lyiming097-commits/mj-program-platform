"""Append all-type batch cases using real receiving and issue services."""
from uuid import uuid4
from django.db import transaction
from django.utils import timezone
from .batch_case import initialize_batch_case
from ..source_documents.models import ProductionTask, OutsourcedOrder
from ..source_documents.services.snapshots import load_source_snapshot
from ..inventory.models import InventoryBalance
from ..application.requisition_posting import save_requisition, prepare_requisition, post_requisition
from ..application.errors import DomainError


@transaction.atomic
def initialize_all_inbound_batch_case(company, actor, case_id, apply=False):
    result=initialize_batch_case(company,actor,case_id,apply=apply)
    scope={'companyId':str(company.pk)}
    today=timezone.localdate().isoformat()
    for kind,model,field in [('production',ProductionTask,'task_no'),('outsourced',OutsourcedOrder,'document_no')]:
        result[kind]=[]
        for index in range(2):
            number=f"{result['prefix']}-{kind}-{index}"
            source=model.objects.filter(company=company,**{field:number}).first()
            if source and source.note!=result['marker']:
                raise DomainError('验收来源标识冲突，未覆盖已有记录',code='ACCEPTANCE_CONFLICT')
            if source is None and apply:
                lines=[{'sourceLineId':str(n),'materialId':material['id']} for n,material in enumerate(result['materials'])]
                data={**scope,'note':result['marker'],'sourceDocumentId':result['marker'],'sourceValid':True,'dueDate':today}
                if kind=='production':
                    data.update(taskNo=number,taskDate=today,sourceDocumentStatus='已下达',workshopName='批量验收车间',
                                lines=[{**line,'plannedQuantity':'5'} for line in lines],feedingLines=[{**lines[1],'plannedQuantity':'1'}])
                else:
                    data.update(documentNo=number,orderDate=today,sourceApprovalFlag=True,supplierName='批量验收委外',
                                lines=[{**line,'orderedQuantity':'5','unitPrice':'0'} for line in lines])
                source=load_source_snapshot(kind,data,actor=actor)
            item={'id':str(source.pk) if source else None,'number':number}
            if source and kind=='production':
                req=source.production_requisitions_production_task_id.first()
                if not req and apply:
                    stock=InventoryBalance.objects.get(pk=result['stockIds'][1])
                    req=save_requisition({**scope,'taskId':str(source.pk),'warehouseId':str(stock.warehouse_id),'date':today,
                        'receiverName':'批量退料验收领料人','note':result['marker'],
                        'lines':[{'feedingLineId':str(source.feeding_lines.get().pk),'balanceId':str(stock.pk),'preparedQuantity':'1'}]},actor=actor,version=None)
                    req=prepare_requisition(req.pk,actor=actor,version=req.revision)
                    req=post_requisition(req.pk,actor=actor,key=uuid4(),version=req.revision,payload={**scope,
                        'lines':[{'id':str(req.lines.get().pk),'actualQuantity':'1'}]})
                item['issueId']=str(req.outbound_order_id) if req and req.outbound_order_id else None
            result[kind].append(item)
    return result
