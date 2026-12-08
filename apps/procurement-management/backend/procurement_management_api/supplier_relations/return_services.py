from decimal import Decimal
from django.utils import timezone
from ..catalogs.models import Item
from ..shared.errors import require
from ..shared.services import check_version, touch
from ..shared.serializers import record
from ..audit.services import log
from .models import SupplierAgreement, ReturnControlMaterial, ReturnControlFollowup
from .services import execute, require_ledger_supplier
from .return_queries import visible_controls

FIELDS = {'returnCategory':'return_category', 'itemName':'item_name', 'itemCode':'item_code', 'contactName':'contact_name',
    'contactPhone':'contact_phone', 'quantityLimit':'quantity_limit', 'conditionText':'condition_text', 'mouldFee':'mould_fee',
    'returnAmount':'return_amount', 'contractDate':'contract_date', 'ownerUserId':'owner_user_id', 'effectiveFrom':'effective_from',
    'effectiveTo':'effective_to', 'openingQuantity':'opening_quantity', 'openingBasis':'opening_basis', 'basis':'basis', 'unit':'unit'}


def require_control(ctx, pk, *, lock=False):
    query=visible_controls(ctx)
    if lock: query=query.select_for_update()
    row=query.filter(pk=pk).first()
    require(row is not None, '返还约定不存在或无权访问', code='NOT_FOUND', status=404)
    return row


def save_control(ctx, data, pk=None):
    def save():
        profile=require_ledger_supplier(ctx, data['supplierId'], None)
        # Supplier deletion and creation share this lock; actual FK still protects it.
        from ..catalogs.models import Supplier
        Supplier.objects.select_for_update().get(pk=profile.supplier_id)
        row=require_control(ctx, pk, lock=True) if pk else SupplierAgreement(supplier_id=data['supplierId'],
            agreement_type='rebate', metric='quantity', created_by_user_id=ctx.user_id)
        previous=record(row) if pk else None
        items=list(Item.objects.select_for_update().filter(pk__in=data['materialIds']).order_by('pk'))
        require(len(items)==len(data['materialIds']), '关联物料不存在，请刷新核对')
        units={item.unit for item in items}
        require(len(units)<=1 and '' not in units, '累计物料必须使用相同的非空单位，不支持自动换算')
        unit=next(iter(units), data['unit'])
        require(not data['unit'] or data['unit']==unit, '约定单位与累计物料单位不一致')
        require(not data['openingQuantity'] or bool(unit), '历史期初数量必须填写单位')
        if pk:
            check_version(row, data['expectedVersion'])
            require(row.status!='closed', '已关闭约定不能修改', status=409)
            require(row.supplier_id==data['supplierId'], '已有约定不能更换供应商')
            old_ids=set(row.return_materials.values_list('item_id',flat=True))
            previous['materialIds']=sorted(str(x) for x in old_ids)
            require(row.opening_quantity==data['openingQuantity'] or bool(data['openingBasis'].strip()), '调整历史期初数量必须填写依据')
            changed = old_ids!=set(data['materialIds']) or row.opening_quantity!=data['openingQuantity'] or row.effective_from!=data['effectiveFrom'] or row.effective_to!=data['effectiveTo'] or row.unit!=unit
            require(not changed or data['recalculationConfirmed'], '累计依据发生变化，请确认重新计算', code='RECALCULATION_CONFIRMATION_REQUIRED', status=409)
        else: changed=False
        people={x['userId'] for x in ctx.employees if x.get('status')=='active' and x.get('accountStatus')!='disabled'}
        require(data['ownerUserId'] in people or (pk and row.owner_user_id==data['ownerUserId']), '请选择有效负责人')
        for key,field in FIELDS.items():
            if key in data: setattr(row,field,data[key])
        if not pk:
            row.contact_name=data.get('contactName',profile.supplier.contact_name)
            row.contact_phone=data.get('contactPhone',profile.supplier.contact_phone)
        row.unit=unit
        if changed or (previous and (previous['conditionText']!=row.condition_text or previous['quantityLimit']!=(str(row.quantity_limit) if row.quantity_limit is not None else None))):
            row.manually_achieved=False;row.achievement_note=''
        if pk: touch(row,ctx)
        else: row.save()
        current={x.item_id:x for x in row.return_materials.all()}
        for item_id, link in current.items():
            if item_id not in data['materialIds']: link.delete()
        for item in items:
            if item.pk not in current:
                ReturnControlMaterial.objects.create(agreement=row,item=item,unit=item.unit,created_by_user_id=ctx.user_id)
            elif current[item.pk].unit!=unit:
                current[item.pk].unit=unit;touch(current[item.pk],ctx)
        if pk:
            ReturnControlFollowup.objects.create(agreement=row, kind='edit', occurred_on=timezone.localdate(),
                note='修改约定并确认重新计算' if changed else '修改约定资料', created_by_user_id=ctx.user_id)
        log(ctx,row,'return_control_edit' if pk else 'return_control_create',{'before':previous,'after':record(row),'materialIds':data['materialIds']})
        return {'id':str(row.pk),'version':str(row.row_version)}
    return execute(ctx,None,data['operationId'],{'kind':'return-control-save','id':str(pk) if pk else None,**data},save)


def followup(ctx, pk, data):
    def save():
        row=require_control(ctx,pk,lock=True)
        check_version(row,data['expectedVersion'])
        require(row.status!='closed','约定已关闭',status=409)
        if data['kind']=='eligibility':
            require(row.quantity_limit is None, '数字门槛由系统判断，不支持人工确认')
            row.manually_achieved=True;row.achievement_note=data['note']
        if data['kind']=='close':
            row.status='closed';row.close_reason=data['note'];row.closed_at=timezone.now();row.closed_by_user_id=ctx.user_id
        require(not row.return_followups.filter(kind='completed').exists() or data['kind'] in ['note','close'], '已登记返还完成，仅可补充跟进或关闭')
        entry=ReturnControlFollowup.objects.create(agreement=row,kind=data['kind'],amount=data['amount'],
            occurred_on=data['occurredOn'],note=data['note'],created_by_user_id=ctx.user_id)
        touch(row,ctx);log(ctx,row,'return_control_followup',record(entry))
        return {'id':str(row.pk),'version':str(row.row_version),'followupId':str(entry.pk)}
    return execute(ctx,None,data['operationId'],{'kind':'return-control-followup','id':str(pk),**data},save)
