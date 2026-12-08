from datetime import datetime, time
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from warehouse_management_api.inventory.models import InitialStockImport, InitialStockImportRow, InventoryBalance, InventoryLedgerEntry, InventoryLot
from warehouse_management_api.master_data.models import Material, Warehouse, WarehouseLocation
from ..inventory.balances import ensure_balance
from ..inventory.locking import lock_command
from ..inventory.posting import MovementRequest, SourceRef, post_movement
from ..application.contracts import parse_date, parse_decimal, command_key
from ..application.errors import DomainError
from ..companies.scope import validate_payload_company, assert_same_company
from .inventory_costs import inventory_cost, require_zero_cost_confirmation


def _header(payload):
    try:
        warehouse_id=int(payload["warehouseId"])
        year,period=int(payload["fiscalYear"]),int(payload["fiscalPeriod"])
        cutoff=parse_date(payload["balanceAsOfDate"])
    except (KeyError,ValueError,TypeError):
        raise DomainError("请填写仓库、截止日期和会计期间",code="INVALID_INITIAL_IMPORT") from None
    warehouse=Warehouse.objects.filter(pk=warehouse_id,status="在用").first()
    if warehouse is None or year<1 or period<1:
        raise DomainError("仓库或会计期间无效",code="INVALID_INITIAL_IMPORT")
    validate_payload_company(payload,warehouse,required=True)
    rows=payload.get("rows")
    if not isinstance(rows,list) or not rows or len(rows)>10000:
        raise DomainError("导入必须有1至10000行数据",code="INVALID_INITIAL_IMPORT")
    return warehouse,year,period,cutoff,rows


def _row_values(row, company):
    if not isinstance(row,dict):raise DomainError("导入行必须为对象",code="INVALID_INITIAL_ROW")
    values={"material_code":str(row.get("materialCode",row.get("code",""))).strip(),
            "material_name":str(row.get("materialName",row.get("name",""))).strip(),
            "material_category":str(row.get("category","未分类")),"specification":str(row.get("specification",row.get("spec","未填写"))),
            "unit":str(row.get("unit","件")),"location_code":str(row.get("locationCode",row.get("location","待分配"))).strip(),
            "batch_no":str(row.get("batchNo",row.get("batch","期初"))).strip()}
    if not values["material_code"] or not values["material_name"] or len(values["material_code"])>128 or len(values["material_name"])>255 or len(values["specification"])>500 or not values["unit"] or len(values["unit"])>32 or not values["location_code"] or len(values["location_code"])>64 or not values["batch_no"] or len(values["batch_no"])>128:
        raise DomainError("物料名称、编码、单位、库位和批次必须有效",code="INVALID_INITIAL_ROW")
    for field,keys in {"on_hand_quantity":("onHandQuantity","available"),"locked_quantity":("lockedQuantity","locked"),"safety_quantity":("safetyQuantity","safety")}.items():
        value=next((row[k] for k in keys if k in row),"0")
        values[field]=parse_decimal(value,places=6,max_digits=22 if field=="unit_cost" else 20)
    cost = row.get('unitCost')
    if values['on_hand_quantity'] == 0 and (cost is None or isinstance(cost, str) and not cost.strip()):
        cost = '0'
    values['unit_cost'] = inventory_cost(cost)
    if values["locked_quantity"]>values["on_hand_quantity"]:
        raise DomainError("锁定库存不能超过现有库存",code="INVALID_INITIAL_ROW")
    if row.get("companyId") not in (None,"",str(company.pk),company.pk) or row.get("companyCode") not in (None,"",company.code):
        raise DomainError("导入行包含其他公司",code="COMPANY_MISMATCH")
    material=Material.objects.filter(code=values["material_code"]).first()
    if material is None:
        raise DomainError("物料档案不存在，请先在全局物料档案中维护",code="MATERIAL_NOT_FOUND")
    if material.unit != values["unit"]:
        raise DomainError("当前不支持单位换算",code="UNIT_CONVERSION_UNSUPPORTED")
    if material.status != "启用":
        raise DomainError("物料档案已停用",code="INVALID_MATERIAL")
    values["material"] = material
    values["material_name"] = material.name
    values["material_category"] = material.category
    values["specification"] = material.specification
    values["unit"] = material.unit
    values["safety_quantity"] = Decimal(0)
    return values


@transaction.atomic
def preview_initial_stock(payload,*,actor):
    warehouse,year,period,cutoff,rows=_header(payload)
    job=InitialStockImport.objects.create(warehouse=warehouse,balance_as_of_date=cutoff,fiscal_year=year,fiscal_period=period,file_name=str(payload.get("fileName",""))[:255],total_rows=len(rows))
    seen=set()
    for index,row in enumerate(rows,1):
        try:
            values=_row_values(row,warehouse.company)
            if row.get("companyName") not in (None,"",warehouse.company.name) or row.get("warehouseName") not in (None,"",warehouse.name,str(warehouse.pk)):
                raise DomainError("导入行所属公司或仓库与当前范围不符", code="COMPANY_MISMATCH")
            location = WarehouseLocation.objects.filter(
                warehouse=warehouse,
                code=values["location_code"],
            ).first()
            if location is None or location.status not in ("在用", "预警"):
                raise DomainError("库位不存在或不可用于期初导入", code="INVALID_LOCATION")
            key=(values["material_code"],values["location_code"],values["batch_no"])
            if key in seen:raise DomainError("导入行库存维度重复",code="DUPLICATE_INITIAL_ROW")
            seen.add(key)
            entry=InitialStockImportRow.objects.create(import_job=job,row_number=index,row_status="有效",**values)
            job.valid_rows+=1
        except DomainError as error:
            InitialStockImportRow.objects.create(import_job=job,row_number=index,material_code=str(row.get("code",""))[:64] if isinstance(row,dict) else "",material_name=str(row.get("name",""))[:255] if isinstance(row,dict) else "",row_status="错误",error_message=error.message)
            job.error_rows+=1
    job.save(update_fields=["valid_rows","error_rows","updated_at"])
    return job


@transaction.atomic
def confirm_initial_stock(import_id,*,actor,key,zero_cost_confirmed=False):
    key=command_key(key)
    lock_command("initial_import",key)
    job=InitialStockImport.objects.select_for_update().get(pk=import_id)
    assert_same_company(job)
    if job.status=="已导入":
        if job.imported_by_id!=actor.user_id:
            raise DomainError("该导入已由其他用户完成",code="STOCK_ALREADY_POSTED",status_code=409)
        from .inventory_costs import validate_confirmation_replay
        validate_confirmation_replay(InventoryLedgerEntry.objects.filter(initial_import_row__import_job=job),zero_cost_confirmed)
        return job
    if job.error_rows or job.valid_rows!=job.total_rows or job.status!="预览":
        raise DomainError("请先处理所有导入行错误",code="INVALID_INITIAL_IMPORT")
    if job.warehouse.status!="在用":raise DomainError("仓库已停用",code="INVALID_WAREHOUSE")
    rows=InitialStockImportRow.objects.filter(import_job=job).order_by("material_code","location_code","batch_no","row_number")
    movements = []
    for row in rows:
        lock_command("initial_dimension",f"{job.warehouse_id}:{row.material_code}:{row.location_code}:{row.batch_no}")
        lock_command("material_code",row.material_code)
        material=Material.objects.filter(code=row.material_code).first()
        if material is None:
            raise DomainError("全局物料档案已删除，请重新预览期初导入",code="MATERIAL_NOT_FOUND",status_code=409)
        if material.unit!=row.unit or material.status!="启用":raise DomainError("物料单位或启停状态已变化",code="INVALID_MATERIAL")
        location,_=WarehouseLocation.objects.get_or_create(warehouse=job.warehouse,code=row.location_code)
        if location.status not in ("在用","预警"):raise DomainError("期初库位不可使用",code="INVALID_LOCATION")
        lot,_=InventoryLot.objects.get_or_create(company=job.company,material=material,batch_no=row.batch_no,defaults={"received_date":job.balance_as_of_date,"unit_cost":row.unit_cost,"barcode":f"LOT-{job.company.code}-{material.code}-{row.batch_no}"})
        if lot.unit_cost!=row.unit_cost:raise DomainError("已有批次成本不一致",code="LOT_COST_MISMATCH")
        balance=ensure_balance(material_id=material.pk,lot_id=lot.pk,warehouse_id=job.warehouse_id,location_id=location.pk)
        balance=InventoryBalance.objects.select_for_update().get(pk=balance.pk)
        if InventoryLedgerEntry.objects.filter(balance=balance).exclude(movement_type="initial").exists():
            raise DomainError("已发生正式业务的库存不能覆盖为期初数",code="INITIAL_STOCK_ALREADY_ACTIVE",status_code=409)
        row.material,row.location,row.lot=material,location,lot
        row.save(update_fields=["material","location","lot"])
        delta,lock_delta=row.on_hand_quantity-balance.on_hand_quantity,row.locked_quantity-balance.locked_quantity
        if delta or lock_delta:
            movements.append(MovementRequest(balance.pk,"initial",delta,lock_delta,"initial_stock_import",str(job.pk),SourceRef("initial_import_row_id",row.pk),actor,f"initial:{job.pk}:{row.pk}",timezone.make_aware(datetime.combine(job.balance_as_of_date,time.min)),row.unit_cost,job.fiscal_year,job.fiscal_period,"期初库存导入",zero_cost_confirmed=zero_cost_confirmed))
        row.applied_balance=balance
        row.row_status="已导入"
        row.save(update_fields=["applied_balance","row_status"])
    rows_by_id = {row.pk: row for row in rows}
    require_zero_cost_confirmation([{
        'companyId':str(job.company_id), 'companyName':job.company.name,
        'documentNo':str(job.pk), 'lineId':str(movement.source.line_id),
        'materialId':str(rows_by_id[movement.source.line_id].material_id),
        'materialCode':rows_by_id[movement.source.line_id].material_code,
        'materialName':rows_by_id[movement.source.line_id].material_name,
        'batchNo':rows_by_id[movement.source.line_id].batch_no,
        'quantity':str(movement.quantity_delta), 'unitCost':str(movement.unit_cost),
    } for movement in movements if movement.quantity_delta > 0], zero_cost_confirmed)
    for movement in movements:
        post_movement(movement)
    job.status="已导入"
    job.imported_rows=job.valid_rows
    job.imported_by_id,job.imported_by_name=actor.user_id,actor.name
    job.imported_at=timezone.now()
    job.save()
    return job
