import re
from django.db import transaction
from django.utils import timezone

from warehouse_management_api.inventory.models import InventoryLot
from warehouse_management_api.master_data.models import BarcodeLabel, BarcodeRule, Material, WarehouseLocation
from warehouse_management_api.companies.models import WarehouseCompany
from warehouse_management_api.operations.models import InboundOrder, InventoryCount, OutboundOrder, TransferOrder
from ..inventory.locking import lock_command
from ..application.errors import DomainError
from ..companies.scope import company_of, get_company, scope_queryset, validate_payload_company, assert_same_company

TARGETS={"material":Material,"lot":InventoryLot,"location":WarehouseLocation}


def _target(kind,ident):
    model=TARGETS.get(kind)
    if model is None:raise DomainError("条码绑定目标类型无效",code="INVALID_BARCODE_TARGET")
    try: row=model.objects.filter(pk=int(ident)).first()
    except (ValueError,TypeError,OverflowError):row=None
    if row is None:raise DomainError("条码绑定对象不存在",code="INVALID_BARCODE_TARGET")
    return row


@transaction.atomic
def generate_label(barcode_type,target_type,target_id,*,actor,company_id=None):
    row=_target(target_type,target_id)
    company=get_company(company_id, required=True, active=True) if target_type == 'material' else company_of(row)
    validate_payload_company({"companyId":company_id},row)
    get_company(company.pk,required=True,active=True)
    rule=BarcodeRule.objects.filter(company=company,barcode_type=barcode_type,status="启用").first()
    if rule is None:raise DomainError("条码规则不存在或已停用",code="INVALID_BARCODE_RULE")
    values={}
    if target_type=="material":values={"物料编码":row.code}
    elif target_type=="lot":values={"物料编码":row.material.code,"批次":row.batch_no}
    elif target_type=="location":values={"仓库编码":row.warehouse.code,"库位编码":row.code}
    values["公司编码"]=company.code
    def substitute(match):
        key=match.group(1)
        if key not in values:raise DomainError("条码规则含未知替换字段",code="INVALID_BARCODE_TEMPLATE")
        return str(values[key])
    code=re.sub(r"\{([^{}]+)\}",substitute,rule.format_pattern)
    if "{公司编码}" not in rule.format_pattern:
        prefix,separator,rest=code.partition("-")
        code=f"{prefix}-{company.code}-{rest}" if separator else f"{company.code}-{code}"
    if not code or len(code)>512 or not re.fullmatch(r"[\x20-\x7e]+",code):raise DomainError("条码内容必须为有效可打印编码",code="INVALID_BARCODE")
    lock_command("barcode",code)
    existing=BarcodeLabel.objects.filter(company=company,code=code).first()
    if existing and (existing.target_type!=target_type or existing.target_id!=str(row.pk)):
        raise DomainError("该条码已绑定其他对象",code="BARCODE_BINDING_CONFLICT",status_code=409)
    label,_=BarcodeLabel.objects.get_or_create(company=company,code=code,defaults={"barcode_type":barcode_type,"target_type":target_type,"target_id":str(row.pk),"target_snapshot":getattr(row,"name",getattr(row,"batch_no",getattr(row,"code",""))),"scene":rule.scene,"status":"已绑定"})
    return label


@transaction.atomic
def record_print(payload,*,actor):
    company=get_company(payload.get("companyId"),required=True,active=True,lock=True)
    code=str(payload.get("code","")).strip()
    kind=str(payload.get("barcodeType","")).strip()
    if not code or len(code)>512 or not kind or len(kind)>32:raise DomainError("条码内容或类型无效",code="INVALID_BARCODE")
    lock_command("barcode",code)
    label,_=BarcodeLabel.objects.get_or_create(company=company,code=code,defaults={"barcode_type":kind,"target_type":"snapshot","target_snapshot":str(payload.get("targetSnapshot",""))[:500],"scene":str(payload.get("scene",""))[:128]})
    if label.barcode_type!=kind:raise DomainError("条码类型与既有记录不同",code="BARCODE_BINDING_CONFLICT",status_code=409)
    if label.target_type in TARGETS:
        assert_same_company(label, _target(label.target_type, label.target_id))
    label.printed_at=timezone.now()
    label.status="已打印"
    label.save(update_fields=["printed_at","status","updated_at"])
    return label


def resolve_barcode(code, company_id=None):
    code=str(code or "").strip()
    get_company(company_id)
    matches={}
    scoped_company=get_company(company_id)
    def remember(kind,target,company=None):
        company=company or company_of(target) or scoped_company
        matches[(kind,str(target.pk))]={"targetType":kind,"targetId":str(target.pk),"code":code,
            "companyId":str(company.pk) if company else '',"companyName":company.name if company else '',
            "companyCode":company.code if company else ''}
    for label in scope_queryset(BarcodeLabel.objects.filter(code=code),company_id):
        if label.target_type in TARGETS:
            target = _target(label.target_type, label.target_id)
            assert_same_company(label, target, active=False)
            remember(label.target_type, target)
    for kind,model in (("inbound",InboundOrder),("outbound",OutboundOrder),("transfer",TransferOrder),("count",InventoryCount)):
        for target in scope_queryset(model.objects.all(),company_id).select_related("company"):
            if code in (f"DOC-{target.document_no}",f"DOC-{target.company.code}-{target.document_no}"):
                remember(kind,target)
    companies=[scoped_company] if scoped_company else list(WarehouseCompany.objects.all())
    for material in Material.objects.all():
        if code in (material.code, f"MAT-{material.code}"):
            remember("material",material,scoped_company)
        else:
            legacy_company=next((company for company in companies if code == f"MAT-{company.code}-{material.code}"),None)
            if legacy_company:
                remember("material",material,legacy_company)
    for lot in scope_queryset(InventoryLot.objects.all(),company_id).select_related("company", "material"):
        company=lot.company
        if code in (lot.barcode,f"LOT-{lot.material.code}-{lot.batch_no}",f"LOT-{company.code}-{lot.material.code}-{lot.batch_no}"):
            remember("lot",lot)
    for location in scope_queryset(WarehouseLocation.objects.all(),company_id).select_related("warehouse__company"):
        if code in (f"LOC-{location.warehouse.code}-{location.code}",f"LOC-{location.warehouse.company.code}-{location.warehouse.code}-{location.code}"):
            remember("location",location)
    if len(matches)>1:
        raise DomainError("该旧条码匹配多个业务对象，请先选择具体公司",code="BARCODE_AMBIGUOUS",status_code=409)
    if matches:return next(iter(matches.values()))
    raise DomainError("没有识别到对应业务对象",code="BARCODE_NOT_FOUND",status_code=404)
