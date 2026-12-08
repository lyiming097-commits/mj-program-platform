from decimal import Decimal
from uuid import UUID
from django.utils import timezone

from ..availability import available_quantity
from ..models import InventoryBalance
from ...application.contracts import parse_decimal
from ...application.errors import DomainError
from ...integrations.procurement.models import ProcurementConnection
from ...integrations.procurement.read_api.scope import scope_signature
from ...master_data.models import Warehouse, WarehouseLocation
from .models import StockReservationAllocation, StockReservationEvent

ZERO = Decimal('0')


def require(condition, message, code='RESERVATION_INVALID'):
    if not condition:
        raise DomainError(message, code=code, status_code=409)


def connection_scope(ledger, company=None, expected=None):
    try:
        ledger = UUID(str(ledger))
    except (ValueError, TypeError):
        raise DomainError('请选择真实具体采购账套', code='BINDING_REQUIRED', status_code=409) from None
    row = ProcurementConnection.objects.select_related('company').filter(ledger_id=ledger, enabled=True, company__status='启用').first()
    require(row is not None, '未配置有效采购账套与公司绑定', 'BINDING_REQUIRED')
    require(company is None or str(row.company_id) == str(company), '采购账套与公司不一致', 'COMPANY_MISMATCH')
    warehouses = list(Warehouse.objects.filter(company_id=row.company_id, pk__in=row.warehouse_ids, status='在用').order_by('pk'))
    require(bool(warehouses) and {str(x.pk) for x in warehouses} == set(map(str, row.warehouse_ids)), '允许仓库为空或已失效', 'WAREHOUSE_SCOPE_INVALID')
    require(bool(expected) and scope_signature(row, warehouses) == expected, '采购仓储绑定范围已变化，请刷新', 'BINDING_CHANGED')
    return row, warehouses


def validate_items(owner, payload, target_connection):
    items = owner.get('items')
    require(isinstance(items, list) and len(items) <= 2000, '预留明细格式错误')
    result = []
    for item in items:
        require(isinstance(item, dict), '预留明细必须为对象')
        from ...application.common import get_object
        from ...master_data.models import Material
        material = get_object(Material, item.get('materialId'))
        from ...master_data.catalog_sync.readiness import require_usable
        require_usable(material)
        require(material.status == '启用' and material.unit and material.unit == item.get('unit'), '预留物料失效或单位不一致', 'UNIT_MISMATCH')
        source, allowed = connection_scope(item.get('sourceLedgerId', payload['ledgerId']),
            expected=item.get('sourceScopeSignature', payload.get('scopeSignature')))
        ids = item.get('warehouseIds')
        require(isinstance(ids, list) and bool(ids) and len(set(map(str, ids))) == len(ids)
            and set(map(str, ids)) <= {str(x.pk) for x in allowed}, '预留仓库超出绑定范围', 'WAREHOUSE_SCOPE_INVALID')
        quantity = parse_decimal(item.get('quantity'))
        require(quantity > 0, '预留数量必须大于零')
        if item.get('itemId'):
            require(source.material_bindings.filter(item_id=item['itemId'], material_id=item.get('materialId'), source_unit=item.get('unit')).exists(),
                '物料稳定关联或单位不一致', 'BINDING_CONFLICT')
        target = None
        if source.company_id != target_connection.company_id:
            target = WarehouseLocation.objects.select_related('warehouse').filter(pk=item.get('toLocationId'),
                warehouse_id=item.get('toWarehouseId'), warehouse__company_id=target_connection.company_id,
                warehouse__status='在用', warehouse_id__in=target_connection.warehouse_ids, status__in=('在用', '预警')).first()
            require(target is not None, '跨公司预留须选择调入公司有效仓库和库位', 'INVALID_TRANSFER_DESTINATION')
        result.append((item, quantity, list(map(str, ids)), target))
    return result


def change_hold(allocation, desired):
    stock = allocation.balance
    delta = desired - allocation.held_quantity
    require(delta <= available_quantity(stock) if delta > 0 else True, '可分配库存不足，其他任务可能已预留', 'INSUFFICIENT_STOCK')
    stock.business_reserved_quantity += delta
    stock.row_version += 1
    stock.save(update_fields=['business_reserved_quantity', 'row_version', 'updated_at'])
    allocation.held_quantity = desired
    allocation.save(update_fields=['held_quantity'])


def event(reservation, actor, kind, allocation=None, quantity=ZERO, text=''):
    return StockReservationEvent.objects.create(reservation=reservation, allocation=allocation, event_type=kind,
        quantity=quantity, text=text, effective_user_id=actor.user_id, actor_user_id=actor.actor_user_id)


def allocate(reservation, specs, balances, reusable, actor):
    entries = []
    for item, quantity, warehouses, target in specs:
        candidates = sorted((stock for stock in balances.values() if str(stock.warehouse_id) in warehouses
            and str(stock.material_id) == str(item['materialId'])), key=lambda s: (s.lot.received_date, s.pk))
        remaining = quantity
        for stock in candidates:
            require(stock.material.unit == item.get('unit'), '预留物料单位不一致', 'UNIT_MISMATCH')
            credit = reusable.get(stock.pk, ZERO)
            free = available_quantity(stock)
            # Reuse one's old allocation only while this balance remains usable.
            from ..availability import usable
            take = min(remaining, free + credit) if usable(stock) else ZERO
            if not take:
                continue
            reused = min(credit, take)
            reusable[stock.pk] = credit - reused
            allocation = next((entry for entry, position in entries if entry.balance_id == stock.pk and position == target), None)
            if allocation is None:
                allocation = StockReservationAllocation.objects.create(reservation=reservation, balance=stock, quantity=take)
                entries.append((allocation, target))
            else:
                allocation.quantity += take
                allocation.save(update_fields=['quantity'])
            change_hold(allocation, allocation.held_quantity + take - reused)
            remaining -= take
            event(reservation, actor, 'prepare', allocation, take)
            if not remaining:
                break
        require(not remaining, f"物料 {item['materialId']} 可分配库存不足，缺少 {remaining:.6f}", 'INSUFFICIENT_STOCK')
    return entries
