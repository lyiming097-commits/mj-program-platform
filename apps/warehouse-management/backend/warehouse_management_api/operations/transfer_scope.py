"""The two ownership boundaries of a transfer; other documents remain single-company."""
from django.db import connection

from ..application.errors import DomainError
from ..companies.scope import assert_same_company, get_company

SOURCE_ACTIONS = frozenset(('create', 'delete', 'approve', 'prepare', 'dispatch', 'cancel-reservation'))
TARGET_ACTIONS = frozenset(('arrive', 'receive'))
UNSPECIFIED = object()


def action_reason(doc, company_id, action=None):
    if company_id in (None, '', 'all'):
        return '全部公司仅供查看，请先选择具体公司再办理'
    allowed = {doc.company_id} if action in SOURCE_ACTIONS else {doc.to_warehouse.company_id} if action in TARGET_ACTIONS else {doc.company_id, doc.to_warehouse.company_id}
    if str(company_id) not in {str(ident) for ident in allowed}:
        side = doc.company if action in SOURCE_ACTIONS else doc.to_warehouse.company if action in TARGET_ACTIONS else None
        return f'请切换到{side.name if side else "调拨参与公司"}办理'
    if doc.company.status != '启用' or doc.to_warehouse.company.status != '启用':
        return '调出或调入公司已停用，不能办理业务'
    return ''


def lock_companies(ids):
    """Take all company locks before document/stock locks, including reciprocal transfers."""
    return [get_company(ident, active=True, lock=connection.in_atomic_block)
            for ident in sorted(set(ids))]


def transfer_scope(doc, company_id, action=None):
    source, target = doc.company_id, doc.to_warehouse.company_id
    if company_id is UNSPECIFIED:
        if source != target:
            raise DomainError('跨公司调拨必须明确办理公司', code='COMPANY_REQUIRED')
        company_id = source
    company = get_company(company_id, required=True, active=True)
    allowed = {source} if action in SOURCE_ACTIONS else {target} if action in TARGET_ACTIONS else {source, target}
    if company.pk not in allowed:
        side = '调出' if action in SOURCE_ACTIONS else '调入' if action in TARGET_ACTIONS else '参与'
        raise DomainError(f'请切换到{side}公司办理此调拨单', code='TRANSFER_SIDE_MISMATCH', status_code=409)
    lock_companies((source, target))
    return company


def validate_transfer_ownership(instance):
    """Called by model.save as well as commands, so internal callers cannot bypass it."""
    kind = instance._meta.model_name
    if kind == 'transferorder':
        source, target = instance.from_warehouse, instance.to_warehouse
        lock_companies((source.company_id, target.company_id))
        if not instance.company_id:
            instance.company_id = source.company_id
        assert_same_company(instance, source)
        if instance.pk and not instance._state.adding:
            previous = type(instance).objects.get(pk=instance.pk)
            if (previous.company_id != instance.company_id or
                    previous.from_warehouse_id != source.pk or previous.to_warehouse_id != target.pk):
                raise DomainError('调拨公司和仓库创建后不能修改', code='COMPANY_IMMUTABLE')
        return True
    if kind != 'transferorderline':
        return False
    doc = instance.transfer_order
    lock_companies((doc.company_id, doc.to_warehouse.company_id))
    # The material catalog is global; transfers always preserve the same material identity.
    if not instance.to_material_id:
        instance.to_material = instance.material
    if not instance.to_lot_id and doc.company_id == doc.to_warehouse.company_id:
        instance.to_lot = instance.lot
    if instance.to_material_id != instance.material_id:
        raise DomainError('跨公司调拨必须沿用同一全局物料档案', code='TRANSFER_MATERIAL_MISMATCH')
    if instance.pk and not instance._state.adding:
        previous=type(instance).objects.get(pk=instance.pk)
        immutable=('transfer_order_id','source_balance_id','material_id','lot_id','from_location_id','to_location_id','to_material_id')
        if any(getattr(previous,key)!=getattr(instance,key) for key in immutable):
            raise DomainError('调拨明细的来源与目标归属创建后不能修改',code='COMPANY_IMMUTABLE')
        if previous.to_lot_id and previous.to_lot_id!=instance.to_lot_id:
            raise DomainError('调拨目标批次生成后不能修改',code='COMPANY_IMMUTABLE')
    assert_same_company(doc, doc.from_warehouse, instance.source_balance, instance.lot, instance.from_location)
    assert_same_company(doc.to_warehouse, instance.to_location, instance.to_lot)
    source = instance.source_balance
    if (source.warehouse_id != doc.from_warehouse_id or source.material_id != instance.material_id or
            source.lot_id != instance.lot_id or source.location_id != instance.from_location_id or
            instance.to_location.warehouse_id != doc.to_warehouse_id or
            (instance.to_lot_id and instance.to_lot.material_id != instance.to_material_id)):
        raise DomainError('调拨物料、批次或位置关联不一致', code='INVENTORY_DIMENSION_MISMATCH')
    if not instance.material.unit.strip():
        raise DomainError('物料基本单位不能为空', code='TRANSFER_UNIT_MISMATCH')
    if doc.company_id == doc.to_warehouse.company_id and instance.to_lot_id != instance.lot_id:
        raise DomainError('同公司调拨必须沿用原批次', code='SOURCE_LINE_MISMATCH')
    return True


def validate_transfer_ledger(instance):
    """An incoming ledger belongs to its target material, not the transfer's owning company."""
    if instance._meta.model_name != 'inventoryledgerentry' or not instance.transfer_order_line_id:
        return False
    line = instance.transfer_order_line
    validate_transfer_ownership(line)
    incoming = instance.movement_type == 'transfer_in'
    if instance.movement_type not in ('transfer_in', 'transfer_out'):
        raise DomainError('调拨流水方向错误', code='SOURCE_LINE_MISMATCH')
    doc = line.transfer_order
    material, lot = (line.to_material_id, line.to_lot_id) if incoming else (line.material_id, line.lot_id)
    warehouse = doc.to_warehouse_id if incoming else doc.from_warehouse_id
    location = line.to_location_id if incoming else line.from_location_id
    assert_same_company(instance.material, instance.lot, instance.warehouse, instance.location, instance.balance)
    if (instance.material_id, instance.lot_id, instance.warehouse_id, instance.location_id) != (material, lot, warehouse, location):
        raise DomainError('调拨流水必须属于对应一侧的库存维度', code='SOURCE_LINE_MISMATCH')
    if (instance.balance.material_id, instance.balance.lot_id, instance.balance.warehouse_id,
            instance.balance.location_id) != (material, lot, warehouse, location):
        raise DomainError('调拨流水库存维度不一致', code='SOURCE_LINE_MISMATCH')
    if (instance.quantity_delta != (line.quantity if incoming else -line.quantity) or
            instance.source_document_type != 'transfer' or instance.source_document_no != doc.document_no):
        raise DomainError('调拨流水数量或来源不一致', code='SOURCE_LINE_MISMATCH')
    return True
