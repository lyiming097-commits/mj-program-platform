"""Global physical stock, with company ownership retained in every position."""
from decimal import Decimal
from collections import defaultdict
from django.db.models import Sum

from ....application.contracts import signature
from ....companies.models import WarehouseCompany
from ....inventory.models import InventoryBalance
from ....inventory.availability import available_expression
from ....master_data.models import Material, Warehouse
from ....operations.models import InboundOrderLine
from .projections import VOID
from ....inventory.reservations.versions import stock_version

ZERO = Decimal(0)
FIELDS = ('qualifiedOnHand', 'reservedQuantity', 'pendingInspectionQuantity', 'availableQuantity', 'allocatableQuantity', 'businessReservedQuantity')


def project(codes):
    companies = [{'id': str(c.pk), 'code': c.code, 'name': c.name, 'status': c.status}
                 for c in WarehouseCompany.objects.order_by('code', 'pk')]
    warehouses = list(Warehouse.objects.select_related('company').order_by('company_id', 'pk'))
    scope = signature({'companies': companies,
                       'warehouses': [(w.company_id, w.pk, w.name, w.status) for w in warehouses]})
    materials = Material.objects.order_by('code', 'pk')
    if codes:
        materials = materials.filter(code__in=codes)
    materials = list(materials)
    versions = defaultdict(list)
    for material_id, warehouse_id, pk, version in InventoryBalance.objects.filter(material_id__in=[m.pk for m in materials]).values_list(
            'material_id', 'warehouse_id', 'pk', 'row_version'):
        versions[material_id, warehouse_id].append((pk, version))
    balances = {(r['material_id'], r['warehouse_id']): r for r in InventoryBalance.objects.filter(
        material_id__in=[m.pk for m in materials]).values('material_id', 'warehouse_id').annotate(
            on_hand=Sum('on_hand_quantity'), locked=Sum('locked_quantity'), business_reserved=Sum('business_reserved_quantity'),
            available=Sum(available_expression()))}
    pending = {(r['material_id'], r['inbound_order__warehouse_id']): r['quantity'] for r in
        InboundOrderLine.objects.filter(material_id__in=[m.pk for m in materials],
            inbound_order__purchase_order__isnull=False, inbound_order__quality_checked=False)
        .exclude(inbound_order__status__in=VOID).values('material_id', 'inbound_order__warehouse_id').annotate(quantity=Sum('actual_quantity'))}
    rows = []
    for material in materials:
        positions, totals = [], dict.fromkeys(FIELDS, ZERO)
        for warehouse in warehouses:
            # Absent stock is represented by the material's explicit zero total,
            # rather than inventing a physical position in every warehouse.
            if (material.pk, warehouse.pk) not in balances and (material.pk, warehouse.pk) not in pending:
                continue
            balance = balances.get((material.pk, warehouse.pk), {})
            on_hand, locked = balance.get('on_hand', ZERO), balance.get('locked', ZERO)
            eligible = material.status == '启用' and warehouse.status == '在用' and warehouse.company.status == '启用'
            available = balance.get('available', ZERO)
            quantities = dict(zip(FIELDS, [on_hand, locked, pending.get((material.pk, warehouse.pk), ZERO), available, available if eligible else ZERO,
                balance.get('business_reserved', ZERO)]))
            position = {'companyId': str(warehouse.company_id), 'companyName': warehouse.company.name,
                'stockVersion': stock_version(versions[material.pk, warehouse.pk]),
                'companyStatus': warehouse.company.status, 'warehouseId': str(warehouse.pk),
                'warehouseName': warehouse.name, 'warehouseStatus': warehouse.status, 'allocatable': eligible,
                **{key: format(value, '.6f') for key, value in quantities.items()}}
            position['contentSignature'] = signature(position)
            positions.append(position)
            for key in FIELDS:
                totals[key] += quantities[key]
        row = {'key': str(material.pk), 'materialId': str(material.pk), 'code': material.code,
            'name': material.name, 'model': material.specification, 'category': material.category,
            'safetyQuantity': '0.000000',
            'unit': material.unit, 'status': material.status, 'matched': True, 'positions': positions,
            **{key: format(value, '.6f') for key, value in totals.items()}}
        row['contentSignature'] = signature(row)
        rows.append(row)
    found = {m.code for m in materials}
    rows.extend({'key': 'missing:' + code, 'code': code, 'matched': False, 'positions': []} for code in codes if code not in found)
    return scope, sorted(rows, key=lambda row: (row['code'], row['key'])), companies
