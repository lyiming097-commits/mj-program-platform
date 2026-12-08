"""Display the complete confirmed BOM without relaxing feeding eligibility."""
from decimal import Decimal
from ..bom.disposition_services import disposition_source
from ..bom.material_requirements import assembly_lines, planned_quantities
from ..bom.reservation_basis import ReservationBasis
from ..warehouse_sync.reservations.models import WarehouseReservationOwner
from ..workshops.feeding_services import _confirmed_run


def blocked_reason(line, reservation, basis):
    if not line.item_id:
        return '材料未匹配采购物料档案，请先匹配并重新确认拆料。'
    if not line.item.enabled:
        return '采购物料档案已停用，请先核对物料档案。'
    if reservation and not basis.matches(reservation, line):
        return 'BOM 来源已变化，请重新核对并保存当前材料的库存使用计划。'
    if reservation and reservation.status != 'active':
        return '材料预留尚未生效或已失效，请先核对库存使用计划。'
    if not reservation:
        return '当前 BOM 材料未预留，请先保存库存使用计划。'
    if not reservation.facts.get('companyId'):
        return '材料预留尚未确认公司归属，请先核对库存使用计划。'
    return ''


def feeding_materials(sheet_line):
    product, split = sheet_line.target.task_product, sheet_line.target.split_key
    run = _confirmed_run(product, split)
    if not run:
        return []
    lines = list(run.lines.select_related('item').order_by('line_no', 'id'))
    direct_ids = {line.pk for line in assembly_lines(lines)}
    demands = planned_quantities(run)
    basis = ReservationBasis(run)
    reservations = {owner.owner_key:owner for owner in WarehouseReservationOwner.objects.filter(
        product=product, split_key=split, owner_key__startswith='bom:').prefetch_related('feeding_plans__workshop')}
    rows = []
    for line in lines:
        reservation = reservations.get('bom:'+disposition_source(line))
        owner = reservation if reservation and reservation.status == 'active' and basis.matches(reservation, line) else None
        facts = owner.facts if owner else {}
        plans = list(owner.feeding_plans.all()) if owner else []
        allocated = sum((plan.material_quantity for plan in plans), Decimal(0))
        reason = blocked_reason(line, reservation, basis)
        if line.pk not in direct_ids:
            reason = '前道加工材料，本次装配不直接领用。' + reason
        available = max(Decimal(0), demands[line.pk]-allocated-Decimal(facts.get('legacyConsumedQuantity', facts.get('consumedQuantity','0')))) if owner and not reason else Decimal(0)
        rows.append({'ownerId':str(owner.pk) if owner else None, 'runLineId':str(line.pk),
            'sourceSignature':owner.source_signature if owner else run.source_signature, 'targetId':str(sheet_line.pk), 'scope':'assembly:'+str(sheet_line.target_id),
            'productId':str(product.pk), 'productName':product.item_name, 'splitKey':split,
            'parentRunLineId':str(line.parent_line_id) if line.parent_line_id else None,
            'path':line.source_level_path, 'itemName':line.item_name, 'itemCode':line.item_code, 'unit':line.unit,
            'sourceType':line.source_type, 'directForAssembly':line.pk in direct_ids,
            'demandQuantity':str(demands[line.pk]), 'reservedQuantity':facts.get('reservedQuantity','0'),
            'allocatedQuantity':str(allocated), 'availableQuantity':str(available), 'assignmentBlockedReason':reason,
            'plans':[{'scope':plan.production_scope, 'workshopCode':plan.workshop.code,
                'totalQuantity':str(plan.material_quantity)} for plan in plans]})
    return rows
