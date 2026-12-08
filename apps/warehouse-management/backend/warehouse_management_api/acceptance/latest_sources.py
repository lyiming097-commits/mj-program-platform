"""Explicit append-only sources for exercising the latest receiving workflow locally."""
from django.conf import settings
from django.db import transaction
from warehouse_management_api.master_data.models import Warehouse,Material
from warehouse_management_api.source_documents.models import PurchaseOrder,OutsourcedOrder
from ..application.errors import DomainError
from ..source_documents.services.snapshots import load_source_snapshot

MARKER='warehouse-acceptance:latest-prototype'


@transaction.atomic
def initialize_latest_sources(*,company,actor,day):
    if not settings.DEBUG:raise DomainError('仅允许本地验收',code='LOCAL_ONLY')
    warehouse=Warehouse.objects.filter(company=company,name='原材料一库').first()
    material=Material.objects.filter(code='RM-1008').first()
    if not warehouse or not material:raise DomainError('请先初始化基础验收数据',code='ACCEPTANCE_REQUIRED')
    result={}
    for kind,model,number in [('purchase',PurchaseOrder,'AC-LATEST-PO'),('outsourced',OutsourcedOrder,'AC-LATEST-WW')]:
        existing=model.objects.filter(company=company,document_no=number).first()
        if existing:
            if existing.note!=MARKER:raise DomainError('验收来源号冲突；未覆盖',code='ACCEPTANCE_CONFLICT')
            result[kind]=str(existing.pk);continue
        source=load_source_snapshot(kind,{'companyId':str(company.pk),'documentNo':number,'supplierName':'原型流程验收供应商','orderDate':day.isoformat(),'dueDate':day.isoformat(),'note':MARKER,'warehouseIds':[str(warehouse.pk)],'sourceApprovalFlag':True,'lines':[{'sourceLineId':'1','materialId':str(material.pk),'orderedQuantity':'1000','unitPrice':'18.6'}]},actor=actor)
        result[kind]=str(source.pk)
    return result
