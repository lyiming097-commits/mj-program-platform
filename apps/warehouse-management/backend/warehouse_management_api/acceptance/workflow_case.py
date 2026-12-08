"""Append one explicitly identified browser acceptance case through source services."""
from uuid import UUID
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from warehouse_management_api.master_data.models import Material,Warehouse
from warehouse_management_api.source_documents.models import SalesRequest,ProductionTask,OutsourcedOrder
from ..application.errors import DomainError
from ..source_documents.services.snapshots import load_source_snapshot


@transaction.atomic
def initialize_workflow_case(company,actor,case_id,apply=False,unapproved_sales=False):
    if not settings.DEBUG:raise DomainError('验收命令只允许本地开发环境',code='LOCAL_ONLY')
    try:ident=UUID(case_id).hex
    except ValueError:raise DomainError('验收 case-id 必须为 UUID',code='INVALID_CASE_ID') from None
    marker='warehouse-acceptance:e2e:'+ident
    prefix='AC-'+ident
    material=Material.objects.filter(code='RM-1008',status='启用').first()
    warehouse=Warehouse.objects.filter(company=company,name='原材料一库',status='在用').first()
    if not material or not warehouse:raise DomainError('请先运行基础验收初始化命令',code='ACCEPTANCE_REQUIRED')
    result={'marker':marker,'companyId':str(company.pk),'preview':not apply}
    specs=[('sales',SalesRequest,'request_no','requestNo'),('production',ProductionTask,'task_no','taskNo'),('outsourced',OutsourcedOrder,'document_no','documentNo')]
    for kind,model,field,wire in specs:
        number=prefix+'-'+kind[:2]
        source=model.objects.filter(company=company,**{field:number}).first()
        if source:
            if getattr(source,'note',source.source_document_id)!=marker:raise DomainError('验收编号已被使用，未覆盖已有数据',code='ACCEPTANCE_CONFLICT')
        elif apply:
            base={'companyId':str(company.pk),wire:number,'sourceDocumentId':marker,'sourceValid':True}
            if kind!='sales':base['note']=marker
            line={'sourceLineId':'1','materialId':str(material.pk)}
            today=timezone.localdate().isoformat()
            if kind=='sales':
                base.update(salesOrderNo=number,customerName='原型出库验收客户',requestDate=today,currentApprovalStatus='已通过',approval={'status':'已通过','approverName':'验收主管','opinion':'仅验收记录'},lines=[{**line,'requestedQuantity':'2'}],deliveryPushes=[{'pushNo':number+'-P','pushedAt':timezone.now().isoformat(),'lines':[{'sourceLineId':'1','quantity':'2'}]}])
            elif kind=='production':
                base.update(taskDate=today,dueDate=today,sourceDocumentStatus='已下达',workshopName='原型领料验收车间',lines=[{**line,'plannedQuantity':'3'}],feedingLines=[{**line,'plannedQuantity':'6'}])
            else:
                base.update(orderDate=today,dueDate=today,supplierName='原型委外验收供应商',sourceApprovalFlag=True,lines=[{**line,'orderedQuantity':'3','unitPrice':'18.6'}],feedingLines=[line])
            source=load_source_snapshot(kind,base,actor=actor)
            if kind=='sales' and unapproved_sales:
                # Keep a real warehouse handoff history while making the
                # current approval invalid for the rejection assertion.
                type(source).objects.filter(pk=source.pk).update(current_approval_status='待主管审批')
                source.refresh_from_db()
        result[kind]={'id':str(source.pk) if source else None,'number':number}
        if source and kind=='sales':result['outboundId']=str(source.delivery_pushes.get().outbound_order.pk)
    return result
