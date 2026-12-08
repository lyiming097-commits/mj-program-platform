"""Default read-only audit. Any ambiguity blocks the whole historical switch."""
from collections import defaultdict
from decimal import Decimal
from uuid import UUID
from django.db import connection
from ....catalogs.models import Ledger
from ....shared.errors import DomainError, require
from ....shared.services import signature
from ...live_inventory import read_inventory
from ..bindings import read_binding
from .collect import collect


def audit(ledger_ids=None, *, client=None):
    require(not connection.in_atomic_block, '历史核对不能在数据库写锁内等待仓储', status=500)
    if ledger_ids is not None:
        require(isinstance(ledger_ids, (list, tuple)) and bool(ledger_ids), '必须明确选择核对账套', code='INVALID_LEDGER_SCOPE', status=400)
        try:
            ledger_ids = [UUID(str(value)) for value in ledger_ids]
        except (TypeError, ValueError, AttributeError):
            raise DomainError('核对账套须为真实唯一ID', code='INVALID_LEDGER_SCOPE', status=400) from None
        require(len(set(ledger_ids)) == len(ledger_ids), '核对账套不能重复', code='INVALID_LEDGER_SCOPE', status=400)
    ledgers = list(Ledger.objects.filter(enabled=True, **({'pk__in':ledger_ids} if ledger_ids is not None else {})).order_by('pk'))
    require(ledger_ids is None or len(ledgers) == len(ledger_ids), '核对范围包含不存在或停用的账套', code='INVALID_LEDGER_SCOPE', status=400)
    plans, conflicts = collect([row.pk for row in ledgers])
    bindings, positions = {}, {}
    def problem(code, message, plan=None):
        conflicts.append({**({key: plan.get(key, '') for key in ('ledgerId', 'taskId', 'taskNumber', 'sourceKind', 'recordId', 'ownerKey')} if plan else {}), 'code': code, 'message': message})
    needed = {str(row.pk) for row in ledgers} | {part['sourceLedgerId'] for plan in plans for part in plan['allocations']}
    for ledger_id in sorted(needed):
        try:
            bindings[ledger_id] = read_binding(ledger_id, client=client)
        except DomainError as error:
            affected = [plan for plan in plans if plan['ledgerId'] == ledger_id or any(part['sourceLedgerId'] == ledger_id for part in plan['allocations'])]
            for plan in affected or [None]:
                problem(error.code, str(error), plan or {'ledgerId': ledger_id})
    read = None
    if plans and all(plan['ledgerId'] in bindings for plan in plans):
        try:
            read = read_inventory(plans[0]['ledgerId'], {plan['itemId'] for plan in plans if plan['itemId']}, client=client)
            positions = {(row['materialId'], part['companyId'], part['warehouseId']): part
                for row in read['rows'] if row.get('matched') for part in row['positions']}
        except DomainError as error:
            problem(error.code, str(error))
    fixed, flexible = defaultdict(list), defaultdict(list)
    for plan in plans:
        binding = bindings.get(plan['ledgerId'])
        material = binding and binding['materials'].get(plan['itemId'])
        if not material or material.get('unit') != plan['unit']:
            problem('WAREHOUSE_MATERIAL_UNBOUND', '稳定物料关联缺失或基本单位不一致', plan)
            continue
        if not plan['allocations']:
            flexible[(str(material['materialId']), str(binding['companyId']))].append(plan)
        for part in plan['allocations']:
            source = bindings.get(part['sourceLedgerId'])
            source_material = source and source['materials'].get(plan['itemId'])
            if not source or not source_material or str(source_material['materialId']) != str(material['materialId']) or source_material.get('unit') != plan['unit'] or part['warehouseId'] not in list(map(str, source['warehouseIds'])) or part['companyId'] and str(source['companyId']) != part['companyId']:
                problem('WAREHOUSE_SCOPE_INVALID', '历史分配仓库、公司或物料与管理员绑定不一致', plan)
                continue
            fixed[(str(material['materialId']), str(source['companyId']), part['warehouseId'])].append((plan, Decimal(part['quantity'])))
    remaining = {key: Decimal(value['availableQuantity']) if value.get('allocatable') else Decimal(0) for key, value in positions.items()}
    for key, rows in fixed.items():
        demand = sum((amount for _, amount in rows), Decimal(0))
        free = remaining.get(key, Decimal(0))
        if demand > free:
            for plan, _ in rows:
                problem('INSUFFICIENT_STOCK', f'仓库 {key[2]} 全部历史需求 {demand:.6f}，当前可分配 {free:.6f}；整批停止，不选择任务优先级', plan)
        remaining[key] = max(Decimal(0), free-demand)
    for (material_id, company_id), rows in flexible.items():
        allowed = set(map(str, bindings[rows[0]['ledgerId']]['warehouseIds']))
        demand = sum((Decimal(plan['quantity']) for plan in rows), Decimal(0))
        free = sum((value for key, value in remaining.items() if key[0] == material_id and key[1] == company_id and key[2] in allowed), Decimal(0))
        if demand > free:
            for plan in rows:
                problem('INSUFFICIENT_STOCK', f'公司 {company_id} 物料 {material_id} 剩余历史需求 {demand:.6f}，可分配 {free:.6f}；整批停止', plan)
    value = {'readOnly': True, 'canCutover': bool(ledgers) and not conflicts, 'ledgerIds': [str(row.pk) for row in ledgers],
        'plans': plans, 'conflicts': conflicts, 'bindings': bindings,
        'inventory': read, 'planCount': len(plans)}
    value['auditSignature'] = signature({'plans': plans, 'bindings': bindings,
        'inventory': [{key: row.get(key) for key in ('materialId', 'positions')} for row in (read or {}).get('rows', [])]})
    return value
