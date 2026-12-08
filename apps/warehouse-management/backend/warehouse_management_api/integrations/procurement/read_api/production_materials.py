"""Task-scoped material facts and global stock, without creating read snapshots."""
from collections import defaultdict
from decimal import Decimal, localcontext
from uuid import UUID

from django.db import connection, transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from ....application.contracts import signature
from ....application.errors import DomainError
from ....companies.models import WarehouseCompany
from ....inventory.availability import available_expression, usable
from ....inventory.models import InventoryBalance
from ....inventory.reservations.models import (
    StockReservation, StockReservationAllocation, ReservationRequisitionBinding,
)
from ....master_data.models import Material
from ....source_documents.models import ProductionFeedingLine
from ....operations.models import OutboundOrderLine
from ..models import ProcurementConnection
from .auth import authorize

ZERO = Decimal(0)


def invalid(message='材料查询参数无效'):
    raise DomainError(message, code='INVALID_QUERY')


def parameters(data):
    if not isinstance(data, dict) or set(data) - {'materialCodes', 'scope', 'targets'}:
        invalid()
    codes, targets, scope = data.get('materialCodes'), data.get('targets', []), data.get('scope')
    if not isinstance(codes, list) or not 1 <= len(codes) <= 200 or any(
            not isinstance(c, str) or not c or len(c) > 128 for c in codes):
        invalid('每批须查询 1 至 200 个材料编码')
    if not isinstance(targets, list) or len(targets) > 200:
        invalid('每批最多查询 200 条任务用料')
    if scope is not None:
        try:
            if not isinstance(scope, dict) or set(scope) != {'ledgerId', 'taskId'}:
                invalid()
            UUID(str(scope['ledgerId'])); UUID(str(scope['taskId']))
        except (ValueError, TypeError):
            invalid()
    seen, identities = set(), set()
    allowed = {'key', 'code', 'unit', 'ownerKey', 'ownerId', 'ownerVersion', 'sourceSignature', 'taskId', 'feedingLineId'}
    for row in targets:
        if not isinstance(row, dict) or set(row) - allowed:
            invalid()
        if any(not isinstance(row.get(k), str) or not row[k] or len(row[k]) > maximum
               for k, maximum in (('key', 200), ('code', 128), ('unit', 32))):
            invalid()
        if row['key'] in seen or row['code'] not in codes:
            invalid('用料标识重复或材料超出查询范围')
        seen.add(row['key'])
        if any(row.get(k) is not None and (not isinstance(row[k], str) or len(row[k]) > maximum)
               for k, maximum in (('ownerKey', 160), ('ownerId', 64), ('sourceSignature', 128))):
            invalid()
        for name in ('taskId', 'feedingLineId'):
            if row.get(name):
                try:
                    UUID(str(row[name]))
                except (ValueError, TypeError):
                    invalid()
        if row.get('taskId') and row.get('feedingLineId'):
            identity = (row['taskId'], row['feedingLineId'])
            if identity in identities: invalid('同一任务领料明细不能重复查询')
            identities.add(identity)
        if row.get('ownerVersion') is not None and (type(row['ownerVersion']) is not int or row['ownerVersion'] < 1):
            invalid()
    return sorted(set(codes)), targets, scope


def stock(codes):
    companies = list(WarehouseCompany.objects.order_by('code', 'pk').values('id', 'code', 'name', 'status'))
    materials = {row.code: row for row in Material.objects.filter(code__in=codes)}
    balances = {(r['material_id'], r['warehouse__company_id']): r['quantity'] for r in
                InventoryBalance.objects.filter(material__code__in=codes)
                .values('material_id', 'warehouse__company_id').annotate(quantity=Sum(available_expression()))}
    items = []
    for code in codes:
        material = materials.get(code)
        items.append({'code': code, 'matched': material is not None,
            'materialId': str(material.pk) if material else None, 'unit': material.unit if material else None,
            'companies': [{'companyId': str(c['id']), 'companyCode': c['code'], 'companyName': c['name'],
                'companyStatus': c['status'], 'allocatable': c['status'] == '启用' and material.status == '启用',
                'availableQuantity': format(max(ZERO, balances.get((material.pk, c['id']), ZERO)), '.6f')}
                for c in companies] if material else []})
    return items


def task_facts(targets, scope, materials):
    """A shared owner is never attributed to every execution using that owner."""
    result = {r['key']: {'key': r['key'], 'state': 'unassigned', 'reservedQuantity': None,
                         'consumedQuantity': None, 'sharedReservedQuantity': None} for r in targets}
    if not scope or not targets:
        return list(result.values())
    owners = list(StockReservation.objects.filter(ledger_id=scope['ledgerId'], company_id=scope['companyId'],
        task_id=scope['taskId'], owner_key__in={r.get('ownerKey') for r in targets if r.get('ownerKey')})
        .select_related('command').order_by('revision', 'pk'))
    current = {r.owner_key: r for r in owners if r.command.status != 'cancelled'}
    history = [r.pk for r in owners if r.command.status == 'confirmed' or current.get(r.owner_key) == r]
    allocations = list(StockReservationAllocation.objects.filter(reservation_id__in=history,
        balance__material__code__in={r['code'] for r in targets}).select_related(
            'balance__material', 'balance__warehouse__company', 'balance__location'))
    by_owner, by_allocation = defaultdict(list), {}
    for row in allocations:
        by_owner[row.reservation_id].append(row)
        by_allocation[row.pk] = row
    bindings = list(ReservationRequisitionBinding.objects.filter(allocation_id__in=by_allocation).values(
        'allocation_id', 'quantity', 'consumed_quantity', 'released_quantity',
        'requisition_line__feeding_line__source_line_id',
        'requisition_line__requisition__production_task__source_document_id'))
    linked, occupied = defaultdict(list), defaultdict(Decimal)
    for row in bindings:
        allocation = by_allocation[row['allocation_id']]
        key = (row['requisition_line__requisition__production_task__source_document_id'],
               row['requisition_line__feeding_line__source_line_id'])
        linked[key].append((allocation, row))
        occupied[allocation.pk] += row['quantity'] - row['consumed_quantity'] - row['released_quantity']
    material_index = {m['code']: m for m in materials}
    feeding = defaultdict(list)
    for row in (ProductionFeedingLine.objects.filter(production_task__company_id=scope['companyId'],
            production_task__source_document_id__in={r.get('taskId') for r in targets if r.get('taskId')},
            source_line_id__in={r.get('feedingLineId') for r in targets if r.get('feedingLineId')})
            .select_related('production_task')):
        feeding[row.production_task.source_document_id, row.source_line_id].append(row)
    # Posted outbound facts also cover verified legacy/manual issues; a binding
    # is a reservation association, not a second source of actual consumption.
    issued = {r['production_feeding_line_id']: r['quantity'] for r in OutboundOrderLine.objects.filter(
        production_feeding_line_id__in=[r.pk for group in feeding.values() for r in group], outbound_order__stock_posted=True)
        .values('production_feeding_line_id').annotate(quantity=Sum('quantity'))}
    for target in targets:
        fact, material = result[target['key']], material_index[target['code']]
        if not material['matched'] or material['unit'] != target['unit']:
            fact['state'] = 'unmatched' if not material['matched'] else 'unit_mismatch'
            continue
        owner = current.get(target.get('ownerKey'))
        if not owner or not target.get('ownerId'):
            continue
        permitted = {r.pk for r in owners if r.owner_key == owner.owner_key and r.pk in history}
        known_source = any(r.pk in permitted and r.source_signature == target.get('sourceSignature') for r in owners)
        if (str(owner.pk) != target['ownerId'] or owner.revision != target.get('ownerVersion')
                or not known_source or owner.status not in ('active', 'cancelled')
                or owner.cancel_requested and owner.status != 'cancelled'
                or owner.frozen_by_id or owner.command.status != 'confirmed' or owner.purpose != 'production'):
            fact['state'] = 'version_mismatch'
            continue
        entries = [e for e in by_owner[owner.pk] if str(e.balance.material_id) == material['materialId']]
        if any(occupied[e.pk] > e.held_quantity for e in entries):
            fact['state'] = 'inconsistent'
            continue
        shared = sum((max(ZERO, e.held_quantity - occupied[e.pk]) for e in entries
                      if e.transfer_line_id is None and e.outbound_line_id is None and usable(e.balance)
                      and str(e.balance.warehouse_id) in scope['warehouseIds']), ZERO)
        fact['sharedReservedQuantity'] = format(shared, '.6f')
        if not target.get('taskId') or not target.get('feedingLineId'):
            continue
        sources = feeding.get((target['taskId'], target['feedingLineId']), [])
        if len(sources) > 1:
            fact['state'] = 'inconsistent'
            continue
        source = sources[0] if sources else None
        if (not source or not source.production_task.source_valid or not source.production_task.feeding_source_valid
                or str(source.material_id) != material['materialId'] or source.unit != target['unit']
                or source.reservation_basis.get('ownerKey') != owner.owner_key
                or any(source.reservation_basis.get(key, '') != expected for key, expected in (
                    ('ledgerId', scope['ledgerId']), ('companyId', scope['companyId']), ('taskId', scope['taskId']),
                    ('productId', str(owner.product_id)), ('splitKey', owner.split_key),
                    ('sourceSignature', target.get('sourceSignature'))))):
            continue
        reserved, consumed = ZERO, issued.get(source.pk, ZERO)
        for allocation, binding in linked[target['taskId'], target['feedingLineId']]:
            if allocation.reservation_id not in permitted or str(allocation.balance.material_id) != material['materialId']:
                continue
            if (owner.status == 'active' and allocation.reservation_id == owner.pk and allocation.transfer_line_id is None
                    and allocation.outbound_line_id is None and usable(allocation.balance)
                    and str(allocation.balance.warehouse_id) in scope['warehouseIds']):
                reserved += min(allocation.held_quantity,
                    binding['quantity'] - binding['consumed_quantity'] - binding['released_quantity'])
        fact.update(state='verified', reservedQuantity=format(reserved, '.6f'), consumedQuantity=format(consumed, '.6f'))
    return list(result.values())


def query(data):
    codes, targets, scope = parameters(data)
    nested = connection.in_atomic_block
    with transaction.atomic(), localcontext() as decimals:
        decimals.prec = 64
        if connection.vendor == 'postgresql' and not nested:
            with connection.cursor() as cursor:
                cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        binding = ProcurementConnection.objects.filter(ledger_id=scope['ledgerId'], enabled=True,
            company__status='启用').first() if scope else None
        resolved = {**scope, 'companyId': str(binding.company_id), 'warehouseIds': list(map(str, binding.warehouse_ids)),
                    'bindingVersion': binding.version} if binding else None
        materials = stock(codes)
        facts = task_facts(targets, resolved, materials)
        return {'asOf': timezone.now().isoformat(), 'scope': 'all-companies',
            'sourceCompanyId': str(binding.company_id) if binding else None,
            'scopeState': 'verified' if binding else 'unlinked',
            'scopeSignature': signature(resolved), 'factVersion': signature([materials, facts]),
            'materials': materials, 'facts': facts}


class ProductionMaterials(APIView):
    authentication_classes = []
    permission_classes = []

    def post(self, request):
        authorize(request)
        return Response({'ok': True, 'item': query(request.data)})
