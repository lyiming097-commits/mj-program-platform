"""Resolve stable UUIDs or explicitly reviewed bindings, never labels or order numbers."""
from uuid import UUID
from ..catalogs.models import Item
from ..purchases.models import PurchaseOrderLine, ReturnRequest
from ..production.models import ProductionLine
from ..tasks.models import TaskProduct
from ..shared.errors import require
from .models import WarehouseObjectBinding

TARGETS = {'material': Item, 'purchase_line': PurchaseOrderLine, 'production_line': ProductionLine,
           'assembly_product': TaskProduct, 'finished_product': TaskProduct, 'return_line': ReturnRequest}


def uuid_value(value):
    try:
        return UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        return None


def local_target(ledger_id, kind, target_id):
    require(kind in TARGETS and uuid_value(target_id), '映射类型或本地目标无效')
    filters = {'pk': target_id}
    if kind != 'material':
        filters['ledger_id'] = ledger_id
    target = TARGETS[kind].objects.filter(**filters).first()
    require(target is not None, '本地映射目标不存在或不属于账套', code='UNBOUND_RECORD', status=409)
    return target


def resolve(ledger_id, company_id, kind, key, candidate=None):
    row = WarehouseObjectBinding.objects.filter(ledger_id=ledger_id, company_id=company_id, kind=kind, external_id=key).first()
    if row:
        return local_target(ledger_id, kind, row.target_id)
    if uuid_value(candidate):
        filters = {'pk': candidate}
        if kind != 'material':
            filters['ledger_id'] = ledger_id
        target = TARGETS[kind].objects.filter(**filters).first()
        if target:
            return target
    require(False, '仓储记录尚未建立稳定关联', code='UNBOUND_RECORD', status=409)


def material_for(ledger_id, payload, materials):
    material_id = str(payload.get('materialId', ''))
    meta = materials.get(material_id, {})
    require(not meta.get('associationConflict'), '同一仓储物料的稳定来源指向不同采购物料', code='BINDING_CONFLICT', status=409)
    item = resolve(ledger_id, str(payload['companyId']), 'material', material_id, meta.get('itemId') or payload.get('itemId'))
    require(item.enabled and item.unit == payload.get('unit') == meta.get('unit', payload.get('unit')), '仓储物料单位或启用状态不匹配', code='BINDING_INVALID', status=409)
    return item


def validate_target(target, item, payload):
    require(target.unit == payload.get('unit') and target.item_id == item.pk,
            '仓储来源的物料或单位与本地明细不一致', code='BINDING_INVALID', status=409)


def source_key(payload):
    prefix = 'issue' if payload['sourceType'] == 'sales' else payload['sourceType']
    return f"{prefix}:{payload['companyId']}:{payload['rawLineId']}"


def materials_from_bindings(ledger_id, company_id, bindings):
    materials = {str(x['payload']['materialId']): dict(x['payload']) for x in bindings if x.get('payload', {}).get('type') == 'material'}
    candidates = {}
    for row in bindings:
        source = row.get('payload', {})
        if source.get('type') != 'source' or not uuid_value(source.get('sourceLineId')):
            continue
        if str(source.get('companyId')) != company_id or str(source.get('ledgerId')) != str(ledger_id):
            continue
        kinds = {'purchase': ['purchase_line'], 'outsource': ['purchase_line'],
                 'production': ['production_line', 'assembly_product'], 'sales': ['finished_product']}.get(source.get('sourceType'), [])
        material_id = str(source.get('materialId'))
        meta = materials.get(material_id, {})
        if meta.get('itemId'):
            continue
        for kind in kinds:
            target = TARGETS[kind].objects.filter(pk=source['sourceLineId'], ledger_id=ledger_id).select_related('item').first()
            # The UUID identifies the target; codes and units only verify its item.
            # Never search for an Item by a label, code or document number here.
            if target and target.item_id and target.item.enabled and target.item.code == meta.get('code') and target.item.unit == source.get('unit') == meta.get('unit') == target.unit:
                candidates.setdefault(material_id, set()).add(str(target.item_id))
    for material_id, item_ids in candidates.items():
        materials[material_id].update({'itemId': next(iter(item_ids))} if len(item_ids) == 1 else {'associationConflict': True})
    return materials
