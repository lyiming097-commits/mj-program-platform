from .catalog_fixture import bind_fixture
"""Explicit local batch case. Every created row is identified as acceptance data."""
from uuid import UUID, uuid4
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from warehouse_management_api.master_data.models import Warehouse, WarehouseLocation, Material
from warehouse_management_api.inventory.models import InventoryBalance
from warehouse_management_api.source_documents.models import PurchaseOrder
from ..application.errors import DomainError
from ..application.inbound_posting import create_inbound, verify_arrival, assign_putaway, complete_inbound
from ..application.purchase_receipt import receive_purchase
from ..source_documents.services.snapshots import load_source_snapshot


@transaction.atomic
def initialize_batch_case(company, actor, case_id, apply=False):
    if not settings.DEBUG:
        raise DomainError('验收命令只允许本地开发环境', code='LOCAL_ONLY')
    try:
        ident = UUID(case_id).hex
    except ValueError:
        raise DomainError('验收 case-id 必须为 UUID', code='INVALID_CASE_ID') from None
    marker = 'warehouse-acceptance:e2e:' + ident
    prefix = 'AC-BATCH-' + ident
    today = timezone.localdate().isoformat()
    result = {'marker': marker, 'companyId': str(company.pk), 'preview': not apply, 'prefix': prefix}
    warehouses, materials, locations = [], [], []
    for index in range(2):
        code = f'{prefix}-W{index}'
        warehouse = Warehouse.objects.filter(company=company, code=code).first()
        if warehouse is None and apply:
            warehouse = Warehouse.objects.create(company=company, code=code, name=code, warehouse_type='原材料库')
        warehouses.append(warehouse)
        location_rows = []
        for number in range(2):
            location = WarehouseLocation.objects.filter(warehouse=warehouse, code=f'AC-{number}').first() if warehouse else None
            if location is None and apply:
                location = WarehouseLocation.objects.create(warehouse=warehouse, code=f'AC-{number}')
            location_rows.append(location)
        locations.append(location_rows)
        material = Material.objects.filter(code=f'{prefix}-M{index}').first()
        if material is None and apply:
            material = Material.objects.create(code=f'{prefix}-M{index}', name=f'批量验收物料 {index}', category='验收物料', unit='件')
            from ..master_data.models import MaterialCompanyProfile
            MaterialCompanyProfile.objects.get_or_create(company=company, material=material, defaults={'default_warehouse': warehouse})
        if material is not None and apply:
            bind_fixture(material)
        materials.append(material)
    result['warehouses'] = [{'id': str(row.pk) if row else None, 'locations': [str(loc.pk) if loc else None for loc in locs]} for row, locs in zip(warehouses, locations)]
    result['materials'] = [{'id': str(row.pk) if row else None, 'code': f'{prefix}-M{index}'} for index, row in enumerate(materials)]
    result['orders'] = []
    for index in range(3):
        number = f'{prefix}-P{index}'
        source = PurchaseOrder.objects.filter(company=company, document_no=number).first()
        if source is None and apply:
            source = load_source_snapshot('purchase', {'companyId': str(company.pk), 'documentNo': number,
                'sourceDocumentId': marker, 'note': marker, 'sourceValid': True, 'sourceApprovalFlag': True,
                'supplierName': '批量验收供应商', 'orderDate': today, 'dueDate': today,
                'warehouseIds': [str(warehouse.pk) for warehouse in warehouses],
                'lines': [{'sourceLineId': str(n), 'materialId': str(material.pk), 'orderedQuantity': '10', 'unitPrice': '0'} for n, material in enumerate(materials)]}, actor=actor)
        result['orders'].append({'id': str(source.pk) if source else None, 'number': number})
        if index == 2 and apply and not source.inbound_orders_purchase_order_id.exists():
            # A fully reserved approved source stays visible, but cannot be
            # selected for another receipt. Unapproved sources never enter it.
            receive_purchase(source.pk, {'companyId':str(company.pk), 'date':today, 'note':marker,
                'lines':[{'lineId':str(line.pk), 'quantity':'10', 'unitCost':'2.5000', 'warehouseId':str(warehouses[0].pk),
                          'locationId':str(locations[0][0].pk)} for line in source.lines.all()]}, actor=actor, key=uuid4())
    if apply:
        for index, quantity in enumerate(['0.5', '5']):
            batch = f'{prefix}-ST{index}'
            if InventoryBalance.objects.filter(material=materials[index], lot__batch_no=batch).exists():
                continue
            doc = create_inbound({'companyId': str(company.pk), 'key': str(uuid4()), 'warehouseId': str(warehouses[0].pk),
                'note': marker, 'lines': [{'materialId': str(materials[index].pk), 'quantity': quantity,
                    'locationId': str(locations[0][0].pk), 'batchNo': batch, 'unitCost':'2.5000'}]}, actor=actor)
            doc = verify_arrival(doc.pk, {'companyId': str(company.pk), 'lines': [{'id': str(line.pk), 'actualQuantity': str(line.registered_quantity)} for line in doc.lines.all()]}, actor=actor, version=doc.updated_at.isoformat())
            doc = assign_putaway(doc.pk, {'companyId': str(company.pk), 'assigneeName': actor.name,
                'lines': [{'id': str(line.pk), 'locationId': str(locations[0][0].pk)} for line in doc.lines.all()]}, actor=actor, version=doc.updated_at.isoformat())
            complete_inbound(doc.pk, actor=actor, key=uuid4())
        result['stockIds'] = [str(pk) for pk in InventoryBalance.objects.filter(material__in=materials, lot__batch_no__startswith=prefix).order_by('pk').values_list('pk', flat=True)]
    return result
