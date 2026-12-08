from .catalog_fixture import bind_fixture
"""Append isolated, labelled workbook acceptance facts without changing business data."""
from uuid import UUID, uuid5, NAMESPACE_URL
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from ..application.errors import DomainError
from ..application.initial_stock_import import preview_initial_stock, confirm_initial_stock
from ..application.stock_adjustment import adjust_stock
from ..master_data.models import Warehouse, WarehouseLocation, Material, MaterialCompanyProfile
from ..source_documents.models import PurchaseOrder
from ..source_documents.services.snapshots import load_source_snapshot
from ..inventory.models import InventoryBalance


@transaction.atomic
def initialize_finance_case(company, actor, case_id, apply=False):
    if not settings.DEBUG:
        raise DomainError('验收命令只允许本地开发环境', code='LOCAL_ONLY')
    try:
        ident=UUID(case_id).hex
    except ValueError:
        raise DomainError('验收 case-id 必须为 UUID', code='INVALID_CASE_ID') from None
    marker='warehouse-acceptance:e2e:'+ident
    prefix='AC-EXCEL-'+ident
    source=PurchaseOrder.objects.filter(company=company,document_no=prefix).first()
    if source and source.note!=marker:
        raise DomainError('验收编号已被使用，未覆盖已有数据',code='ACCEPTANCE_CONFLICT')
    if not apply:
        return {'marker':marker,'preview':True,'companyId':str(company.pk),'number':prefix}
    if not source:
        warehouse=Warehouse.objects.create(company=company,code=prefix,name='Excel验收仓库 '+ident,warehouse_type='原材料库')
        location=WarehouseLocation.objects.create(warehouse=warehouse,code='EXCEL-01')
        materials=[Material.objects.create(code=prefix+'-'+str(index),name='Excel验收物料'+str(index),
                   specification='截图规格'+str(index),unit=unit,category='验收物料') for index,unit in enumerate(('件','张'),1)]
        for material in materials:
            bind_fixture(material)
            MaterialCompanyProfile.objects.create(company=company, material=material, default_warehouse=warehouse)
        today=timezone.localdate().isoformat()
        source=load_source_snapshot('purchase',{'companyId':str(company.pk),'documentNo':prefix,
            'orderDate':today,'dueDate':today,'supplierName':'Excel字段验收供应商','sourceDocumentId':marker,'note':marker,
            'createdByName':'Excel来源制单人','sourceApprovalFlag':True,'sourceApprovedByName':'Excel来源审核人',
            'sourceApprovedAt':timezone.now().isoformat(),'sourceClosedFlag':False,'sourceVoidFlag':False,
            'sourceRedBlue':'blue','sourcePostedFlag':False,'sourcePrintCount':0,'buyerName':'Excel采购经办',
            'warehouseIds':[str(warehouse.pk)],'lines':[{'sourceLineId':str(index),'materialId':str(material.pk),
                'orderedQuantity':'10','unitPrice':'2.1234','taxInclusiveUnitPrice':'2.5000','priceTaxTotal':'25.00',
                'projectName':'Excel字段项目'+str(index),'planningTrackingNo':prefix+'-TRACK',
                'auxiliaryUnit':'箱','auxiliaryQuantity':'0','conversionRate':'0.000001','plannedAmount':'0'} for index,material in enumerate(materials,1)]},actor=actor)
        preview=preview_initial_stock({'companyId':str(company.pk),'warehouseId':str(warehouse.pk),'balanceAsOfDate':today,
            'fiscalYear':int(today[:4]),'fiscalPeriod':int(today[5:7]),'fileName':marker+'.csv','rows':[
                {'code':materials[0].code,'name':materials[0].name,'unit':'件','location':location.code,'batch':'EXCEL-OPEN',
                 'onHandQuantity':'10.000001','lockedQuantity':'0','safetyQuantity':'0','unitCost':'2.1234'}]},actor=actor)
        confirm_initial_stock(preview.pk,actor=actor,key=uuid5(NAMESPACE_URL,marker+':opening'))
        balance=InventoryBalance.objects.get(material=materials[0])
        adjust_stock({'companyId':str(company.pk),'balanceId':str(balance.pk),'date':today,'quantityDelta':'-1.000001','reason':marker},
                     actor=actor,key=uuid5(NAMESPACE_URL,marker+':adjustment'))
    lines=list(source.lines.order_by('line_no'))
    warehouse=MaterialCompanyProfile.objects.get(company=company, material=lines[0].material).default_warehouse
    location=WarehouseLocation.objects.filter(warehouse=warehouse).order_by('pk').first()
    return {'marker':marker,'preview':False,'companyId':str(company.pk),'number':prefix,'purchaseId':str(source.pk),
            'warehouseId':str(warehouse.pk),'locationId':str(location.pk),'materialId':str(lines[0].material_id),
            'materialCode':lines[0].material_code,'lineIds':[str(line.pk) for line in lines]}
