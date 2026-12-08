"""Explicit, repeatable receiving acceptance sources; never overwrite an existing case."""
from uuid import UUID
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from warehouse_management_api.master_data.models import Material, Warehouse, WarehouseLocation
from warehouse_management_api.source_documents.models import ProductionTask, PurchaseOrder, OutsourcedOrder
from ..application.errors import DomainError
from ..source_documents.services.snapshots import load_source_snapshot


@transaction.atomic
def initialize_receiving_case(company, actor, case_id, apply=False):
    if not settings.DEBUG:
        raise DomainError('验收命令只允许本地开发环境', code='LOCAL_ONLY')
    try:
        ident=UUID(case_id).hex
    except ValueError:
        raise DomainError('验收 case-id 必须为 UUID', code='INVALID_CASE_ID') from None
    marker='warehouse-acceptance:e2e:'+ident
    materials=list(Material.objects.filter(status='启用').order_by('pk')[:2])
    available=WarehouseLocation.objects.filter(status='在用').values_list('warehouse_id',flat=True)
    warehouses=list(Warehouse.objects.filter(company=company,status='在用',pk__in=available).order_by('pk')[:2])
    if len(materials)!=2 or len(warehouses)!=2:
        raise DomainError('验收需要两种有效物料及两个带有效库位的仓库', code='ACCEPTANCE_REQUIRED')
    today=timezone.localdate().isoformat()
    base={'companyId':str(company.pk),'sourceDocumentId':marker,'sourceValid':True,'note':marker,'dueDate':today}
    output=[{'sourceLineId':str(index),'materialId':str(material.pk),'plannedQuantity':'3'} for index,material in enumerate(materials,1)]
    purchase={**base,'orderDate':today,'supplierName':'入库条件验收供应商','warehouseIds':[str(warehouses[0].pk)],'sourceApprovalFlag':False,'lines':[{'sourceLineId':'1','materialId':str(materials[0].pk),'orderedQuantity':'3'}]}
    specs=[
        ('production','production',ProductionTask,'task_no',{**base,'taskDate':today,'sourceDocumentStatus':'已下达','workshopName':'逐行位置验收车间','lines':output}),
        ('unreleased','production',ProductionTask,'task_no',{**base,'taskDate':today,'sourceDocumentStatus':'计划','workshopName':'未下达验收车间','lines':output}),
        ('closed','production',ProductionTask,'task_no',{**base,'taskDate':today,'sourceDocumentStatus':'已下达','closedDate':today,'workshopName':'已结案验收车间','lines':output}),
        ('purchase','purchase',PurchaseOrder,'document_no',purchase),
        ('outsourced','outsourced',OutsourcedOrder,'document_no',{**base,'orderDate':today,'supplierName':'未审批委外验收供应商','sourceApprovalFlag':False,'lines':purchase['lines']}),
    ]
    result={'marker':marker,'companyId':str(company.pk),'preview':not apply,'destinations':[
        {'warehouseId':str(warehouse.pk),'locationId':str(WarehouseLocation.objects.filter(warehouse=warehouse,status='在用').order_by('pk').first().pk)} for warehouse in warehouses
    ]}
    for label,kind,model,field,payload in specs:
        number=f'AC-{ident}-{label}'
        source=model.objects.filter(company=company,**{field:number}).first()
        if source and source.note!=marker:
            raise DomainError('验收编号已被使用，未覆盖已有数据',code='ACCEPTANCE_CONFLICT')
        if source is None and apply:
            wire='taskNo' if kind=='production' else 'documentNo'
            source=load_source_snapshot(kind,{**payload,wire:number},actor=actor)
        result[label]={'id':str(source.pk) if source else None,'number':number}
    return result
