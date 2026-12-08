from decimal import Decimal
from django.db import transaction
from django.utils import timezone

from warehouse_management_api.inventory.models import InventoryAdjustment, InventoryAdjustmentLine, InventoryBalance, InventoryLedgerEntry
from warehouse_management_api.master_data.models import Warehouse, WarehouseLocation
from warehouse_management_api.operations.models import InventoryCount, InventoryCountEvent, InventoryCountLine
from ..inventory.locking import lock_command
from ..inventory.posting import MovementRequest,SourceRef,post_movement
from ..application.contracts import parse_decimal,command_key,document_no
from ..application.errors import DomainError
from ..companies.scope import validate_payload_company
from .common import business_time,creator,get_object,require_state,check_version,record_event


@transaction.atomic
def create_count(payload,*,actor):
    warehouse=get_object(Warehouse,payload.get("warehouseId"))
    validate_payload_company(payload,warehouse,required=True)
    if warehouse.status!="在用":raise DomainError("仓库已停用",code="INVALID_WAREHOUSE")
    when=business_time(payload.get("date"))
    query=InventoryBalance.objects.filter(warehouse=warehouse)
    ids=payload.get("balanceIds")
    if ids is not None:
        if not isinstance(ids,list) or not ids or len(ids)!=len(set(map(str,ids))):raise DomainError("盘点库存选择无效",code="INVALID_SCOPE")
        query=query.filter(pk__in=ids)
        if query.count()!=len(ids):raise DomainError("盘点范围包含其他仓库库存",code="INVALID_SCOPE")
    if payload.get("locationId"):
        location=get_object(WarehouseLocation,payload["locationId"])
        if location.warehouse_id!=warehouse.pk:raise DomainError("盘点库位不属于该仓库",code="INVALID_SCOPE")
        query=query.filter(location=location)
    if not query.exists():raise DomainError("盘点范围没有库存记录",code="EMPTY_SCOPE")
    doc=InventoryCount.objects.create(document_no=document_no("PD"),warehouse=warehouse,scope_description=str(payload.get("scopeDescription","全部库存")),planned_date=when.date(),status="待开始",note=str(payload.get("note","")),**creator(actor,payload))
    for index,balance in enumerate(query.order_by("pk"),1):
        InventoryCountLine.objects.create(inventory_count=doc,line_no=index,balance=balance,material=balance.material,lot=balance.lot,location=balance.location,book_quantity=Decimal("0"))
    record_event(InventoryCountEvent,"inventory_count",doc,actor,"创建盘点范围，尚未固定账面数量",after=doc.status)
    return doc


@transaction.atomic
def start_count(count_id,*,actor,version):
    doc=get_object(InventoryCount,count_id,lock=True)
    require_state(doc,("待开始","盘点中"))
    check_version(doc,version)
    before=doc.status
    entries=list(doc.lines.order_by("balance_id","pk"))
    balances={row.pk:row for row in InventoryBalance.objects.select_for_update(of=("self",)).filter(pk__in=[line.balance_id for line in entries]).order_by("pk")}
    for line in entries:
        line.book_quantity=balances[line.balance_id].on_hand_quantity
        line.counted_quantity=None
        line.difference_quantity=Decimal("0")
        line.line_status="待盘点"
        line.counted_by_id=""
        line.counted_by_name=""
        line.counted_at=None
        line.save()
    doc.status="盘点中"
    doc.difference_quantity=Decimal("0")
    doc.save(update_fields=["status","difference_quantity","updated_at"])
    record_event(InventoryCountEvent,"inventory_count",doc,actor,"开始盘点并固定账面数量",before=before,after=doc.status,event_type="start")
    return doc


@transaction.atomic
def save_counted_quantity(count_id,payload,*,actor,version):
    doc=get_object(InventoryCount,count_id,lock=True)
    require_state(doc,("盘点中",))
    check_version(doc,version)
    rows=payload.get("lines")
    if not isinstance(rows,list) or not rows:raise DomainError("请填写实盘数量",code="INVALID_LINES")
    seen=set()
    for row in rows:
        line=get_object(InventoryCountLine,row.get("id"),lock=True)
        if line.inventory_count_id!=doc.pk or line.pk in seen:raise DomainError("盘点明细不属于该任务或重复",code="SOURCE_LINE_MISMATCH")
        seen.add(line.pk)
        line.counted_quantity=parse_decimal(row.get("countedQuantity"))
        line.difference_quantity=line.counted_quantity-line.book_quantity
        line.line_status="已盘点"
        line.counted_by_id,line.counted_by_name=actor.user_id,actor.name
        line.counted_at=timezone.now()
        line.save()
    doc.difference_quantity=sum(doc.lines.values_list("difference_quantity",flat=True),Decimal("0"))
    doc.save(update_fields=["difference_quantity","updated_at"])
    record_event(InventoryCountEvent,"inventory_count",doc,actor,"保存实盘数量，尚未修改库存",before=doc.status,after=doc.status)
    return doc


@transaction.atomic
def confirm_count(count_id,*,actor,key,zero_cost_confirmed=False):
    key=command_key(key)
    lock_command("count_confirm",key)
    doc=get_object(InventoryCount,count_id,lock=True)
    if doc.status=="已完成":
        from .inventory_costs import validate_confirmation_replay
        validate_confirmation_replay(InventoryLedgerEntry.objects.filter(adjustment_line__adjustment__source_count=doc),zero_cost_confirmed)
        return doc
    require_state(doc,("盘点中",))
    start=doc.events.filter(event_type="start").order_by("-pk").first()
    if start is None:raise DomainError("盘点账面基线缺失",code="INVALID_STATE")
    entries=list(doc.lines.select_related("balance","material","lot","location").order_by("balance_id","pk"))
    balances={row.pk:row for row in InventoryBalance.objects.select_for_update(of=("self",)).filter(pk__in=[line.balance_id for line in entries]).order_by("pk")}
    for line in entries:
        balance=balances[line.balance_id]
        if line.counted_quantity is None:raise DomainError("存在未盘点明细",code="INCOMPLETE_COUNT")
        if balance.on_hand_quantity!=line.book_quantity or InventoryLedgerEntry.objects.filter(balance=balance,created_at__gte=start.occurred_at).exclude(quantity_delta=0).exists():
            raise DomainError("盘点开始后库存已变化，请重新盘点",code="STOCK_CHANGED_REQUIRE_RECOUNT",status_code=409)
        if line.counted_quantity<balance.locked_quantity:raise DomainError("实盘数量不能低于已锁定库存",code="INSUFFICIENT_STOCK",status_code=409)
    differences=[line for line in entries if line.difference_quantity!=0]
    from .inventory_costs import require_zero_cost_confirmation, cost_line
    require_zero_cost_confirmation([cost_line(doc,line,line.difference_quantity) for line in differences if line.difference_quantity > 0], zero_cost_confirmed)
    when=business_time(doc.planned_date)
    if differences:
        adjustment=InventoryAdjustment.objects.create(company=doc.company,document_no="TZ-PD-"+str(doc.pk),source_type="count",source_count=doc,adjustment_date=when.date(),status="草稿",reason="盘点差异确认 "+doc.document_no,**creator(actor))
        for index,line in enumerate(differences,1):
            balance=balances[line.balance_id]
            detail=InventoryAdjustmentLine.objects.create(adjustment=adjustment,line_no=index,balance=balance,material=line.material,lot=line.lot,warehouse=doc.warehouse,location=line.location,quantity_delta=line.difference_quantity,quantity_before=line.book_quantity,quantity_after=line.counted_quantity,locked_before=balance.locked_quantity,locked_after=balance.locked_quantity,unit_cost=balance.lot.unit_cost)
            post_movement(MovementRequest(balance.pk,"adjustment",line.difference_quantity,Decimal("0"),"inventory_adjustment",adjustment.document_no,SourceRef("adjustment_line_id",detail.pk),actor,f"count:{doc.pk}:{line.pk}",when,balance.lot.unit_cost,when.year,when.month,adjustment.reason,zero_cost_confirmed=zero_cost_confirmed))
        adjustment.status="已记账"
        adjustment.posted_at=timezone.now()
        adjustment.save(update_fields=["status","posted_at","updated_at"])
    for line in entries:
        line.line_status="差异已确认"
        line.save(update_fields=["line_status","updated_at"])
    doc.status="已完成"
    doc.save(update_fields=["status","updated_at"])
    record_event(InventoryCountEvent,"inventory_count",doc,actor,"确认全部盘点差异并通过库存调整入账",before="盘点中",after=doc.status)
    return doc
