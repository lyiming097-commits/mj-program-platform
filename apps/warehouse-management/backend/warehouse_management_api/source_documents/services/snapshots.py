from django.db import transaction

from warehouse_management_api.master_data.models import Material, Warehouse
from warehouse_management_api.source_documents.models import ProductionFeedingLine, ProductionOutputLine, ProductionTask, PurchaseOrder, PurchaseOrderLine, PurchaseOrderWarehouseScope, SalesRequest, SalesRequestApproval, SalesRequestLine
from ...application.validation import validate_resource
from ...inventory.locking import lock_command
from ...application.errors import DomainError
from ...companies.scope import get_company, validate_payload_company
from ..models import OutsourcedOrder, OutsourcedOrderLine
from .input_validation import validate_snapshot_booleans


SPECS = {
    "outsourced": (OutsourcedOrder,"document_no",[("lines",OutsourcedOrderLine,"outsourced_order")]),
    "purchase": (PurchaseOrder,"document_no", [("lines",PurchaseOrderLine,"purchase_order")]),
    "production": (ProductionTask,"task_no", [("lines",ProductionOutputLine,"production_task"),("feedingLines",ProductionFeedingLine,"production_task")]),
    "sales": (SalesRequest,"request_no", [("lines",SalesRequestLine,"sales_request")]),
}


def _source_lines(parent, payload, groups):
    for key, model, relation in groups:
        rows = payload.get(key, [])
        if not isinstance(rows,list) or len(rows)>2000 or (key=="lines" and not rows):
            raise DomainError("来源明细必须为非空且不超过2000行",code="INVALID_SOURCE_LINES")
        ids = [str(row.get("sourceLineId",row.get("source_line_id",""))).strip() for row in rows if isinstance(row,dict)]
        if len(ids)!=len(rows) or not all(ids) or len(ids)!=len(set(ids)):
            raise DomainError("来源行 ID 缺失或重复",code="INVALID_SOURCE_LINES")
        old = model.objects.filter(**{relation:parent})
        if old.exclude(source_line_id__in=ids).exists():
            raise DomainError("已有来源行不能隐式删除，请核对来源单据",code="SOURCE_RECONCILIATION_REQUIRED",status_code=409)
        next_line_no = max(old.values_list('line_no', flat=True), default=0) + 1
        for index, row in enumerate(rows,1):
            validate_payload_company(row, parent)
            material_id = row.get("materialId",row.get("material_id"))
            try:
                material = Material.objects.filter(pk=material_id).first()
            except (ValueError,TypeError,OverflowError):
                material = None
            if material is None:
                raise DomainError("来源物料不存在",code="INVALID_RELATION")
            from ...master_data.catalog_sync.readiness import require_usable
            require_usable(material)
            unit = row.get("unit",material.unit)
            if unit != material.unit:
                raise DomainError("来源计量单位不同，当前不支持换算",code="UNIT_CONVERSION_UNSUPPORTED")
            entry = old.filter(source_line_id=ids[index-1]).first()
            line_no = entry.line_no if entry else next_line_no
            if entry is None:
                next_line_no += 1
            values = {**row, relation:parent.pk, "companyId":str(parent.company_id), "lineNo":line_no,
                      "sourceLineId":ids[index-1], "materialId":material.pk,
                      "materialCode":row.get("materialCode",material.code),"materialName":row.get("materialName",material.name),
                      "unit":unit,"specification":row.get("specification",material.specification)}
            serializer = validate_resource(model,values,instance=entry)
            if entry:
                for field in ("material", "historical_received_quantity", "historical_qualified_received_quantity"):
                    value = serializer.validated_data.get(field,getattr(entry,field,None))
                    if hasattr(entry,field) and value != getattr(entry,field):
                        raise DomainError("已有来源行物料和切换基线不能改变",code="SOURCE_BASELINE_IMMUTABLE",status_code=409)
                from ..selectors.progress import line_progress
                kind={PurchaseOrderLine:'purchase',ProductionOutputLine:'production_output',ProductionFeedingLine:'production_feeding',SalesRequestLine:'sales',OutsourcedOrderLine:'outsourced'}[model]
                field={PurchaseOrderLine:'ordered_quantity',ProductionOutputLine:'planned_quantity',ProductionFeedingLine:'planned_quantity',SalesRequestLine:'requested_quantity',OutsourcedOrderLine:'ordered_quantity'}[model]
                progress=line_progress(kind,entry.pk)
                from decimal import Decimal
                if serializer.validated_data.get(field,getattr(entry,field))<Decimal(progress['received'])+Decimal(progress['pending']):
                    raise DomainError('来源数量不能小于已办理与待办占用数量',code='SOURCE_QUANTITY_EXCEEDED',status_code=409)
            serializer.save()


@transaction.atomic
def load_source_snapshot(kind,payload,*,actor):
    if kind not in SPECS or not isinstance(payload,dict) or not actor.user_id:
        raise DomainError("来源类别或操作者无效",code="INVALID_SOURCE")
    validate_snapshot_booleans(kind, payload)
    model,number_field,groups = SPECS[kind]
    company=get_company(payload.get("companyId"),required=True,active=True,lock=True)
    number = payload.get(number_field) or payload.get({"document_no":"documentNo","task_no":"taskNo","request_no":"requestNo"}[number_field])
    if not isinstance(number,str) or not number.strip():
        raise DomainError("来源单号必填",code="INVALID_SOURCE")
    lock_command("source_snapshot",f"{company.pk}:{kind}:{number}")
    parent = model.objects.select_for_update().filter(company=company,**{number_field:number}).first()
    if parent and kind == 'production' and actor.user_id != 'service:procurement-management':
        from ...integrations.procurement.production.models import ProcurementProductionBinding
        from ...integrations.procurement.finished_inbounds.models import ProcurementFinishedInbound
        if (ProcurementProductionBinding.objects.filter(production_task=parent).exists()
                or ProcurementFinishedInbound.objects.filter(inbound_order__production_task=parent).exists()):
            raise DomainError('采购车间生产来源只能通过协同接口维护', code='PROCUREMENT_SOURCE_MANAGED', status_code=409)
    if parent and kind in ('purchase', 'outsourced') and actor.user_id != 'service:procurement-management':
        from ...integrations.procurement.models import ProcurementSourceBinding
        if ProcurementSourceBinding.objects.filter(**{'purchase_order' if kind=='purchase' else 'outsourced_order':parent}).exists():
            raise DomainError('已接通采购的来源只能通过采购协同更新', code='PROCUREMENT_SOURCE_MANAGED', status_code=409)
    ignored = {key for key,_,_ in groups} | {"warehouseIds","approval","deliveryPushes","createdById","createdByName"}
    if kind=='outsourced':ignored.add('feedingLines')
    header = {key:value for key,value in payload.items() if key not in ignored}
    for external, snapshot in (('createdById', 'sourceCreatedById'), ('createdByName', 'sourceCreatedByName')):
        if external in payload and snapshot not in header:
            header[snapshot] = payload[external]
    serializer = validate_resource(model,header,instance=parent)
    creator = {"created_by_id":str(payload.get("createdById",actor.user_id)),"created_by_name":str(payload.get("createdByName",actor.name))}
    parent = serializer.save(**creator)
    _source_lines(parent,payload,groups)
    if kind=='outsourced':
        from .outsourced_feeding import load_feeding_lines
        load_feeding_lines(parent,payload.get('feedingLines',[]))
    if kind=="purchase":
        warehouse_ids = payload.get("warehouseIds",[])
        if not isinstance(warehouse_ids,list) or not warehouse_ids:
            raise DomainError("采购来源必须声明允许的收货仓库",code="INVALID_WAREHOUSE_SCOPE")
        if len(set(map(str,warehouse_ids))) != len(warehouse_ids) or Warehouse.objects.filter(company=company,pk__in=warehouse_ids).count()!=len(warehouse_ids):
            raise DomainError("收货仓库范围无效",code="INVALID_WAREHOUSE_SCOPE")
        PurchaseOrderWarehouseScope.objects.filter(purchase_order=parent).exclude(warehouse_id__in=warehouse_ids).delete()
        for warehouse_id in warehouse_ids:
            PurchaseOrderWarehouseScope.objects.get_or_create(purchase_order=parent,warehouse_id=warehouse_id)
    if kind=="sales" and payload.get("approval"):
        approval = payload["approval"]
        validate_payload_company(approval, parent)
        values = {**approval,"salesRequestId":parent.pk,"companyId":str(parent.company_id),"revision":parent.revision}
        existing = SalesRequestApproval.objects.filter(sales_request=parent,revision=parent.revision).first()
        validate_resource(SalesRequestApproval,values,instance=existing).save()
    if kind=='sales' and 'deliveryPushes' in payload:
        from .sales_pushes import load_delivery_pushes
        load_delivery_pushes(parent,payload['deliveryPushes'],actor=actor)
    return parent
