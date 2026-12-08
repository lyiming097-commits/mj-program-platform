"""Sales, miscellaneous shipping, counts and two-stage warehouse transfers."""
from ...application.common import business_time
from ...application.count_posting import create_count, start_count, save_counted_quantity, confirm_count
from ...application.outbound_posting import create_outbound, approve_outbound, post_outbound
from ...application.sales_shipments import prepare_sales_shipment
from ...application.transfer_posting import create_transfer, transition_transfer, dispatch_transfer, receive_transfer
from ...source_documents.services.snapshots import load_source_snapshot
from .catalog import NOTE, operation_key


def seed_shipping(materials, company, warehouse, stocks, day, actor):
    scope = {'companyId': str(company.pk), 'note': NOTE}
    for stage in range(3):
        number = f'DEMO-PA-{company.code}-SALES-{stage + 1:02}'
        source = load_source_snapshot('sales', {'companyId': str(company.pk), 'requestNo': number, 'salesOrderNo': number,
            'sourceDocumentId': number, 'sourceValid': True, 'requestDate': day.isoformat(),
            'customerName': '模拟展示客户（非真实往来方）', 'currentApprovalStatus': '已通过',
            'approval': {'status': '已通过', 'approverName': '模拟审批（非真实审批）', 'opinion': NOTE},
            'lines': [{'sourceLineId': '1', 'materialId': str(materials[stage].pk), 'requestedQuantity': '4'}],
            'deliveryPushes': [{'pushNo': number + '-PUSH', 'pushedAt': business_time(day).isoformat(), 'note': NOTE,
                'lines': [{'sourceLineId': '1', 'quantity': '2'}]}],
        }, actor=actor)
        doc = source.delivery_pushes.get().outbound_order
        # Sales handoff does not copy the source's note; label only the new demo document.
        doc.note = NOTE
        doc.save(update_fields=['note'])
        if stage:
            approve_outbound(doc.pk, actor=actor, version=doc.updated_at)
            doc.refresh_from_db()
            prepare_sales_shipment(doc.pk, {**scope, 'lines': [
                {'id': str(line.pk), 'balanceId': str(stocks[stage].pk)} for line in doc.lines.all()
            ]}, actor=actor, version=doc.updated_at)
            doc.refresh_from_db()
        if stage == 2:
            post_outbound(doc.pk, actor=actor, key=operation_key(number + ':post'))

        other = create_outbound({**scope, 'warehouseId': str(warehouse.pk), 'date': day.isoformat(),
            'targetName': '模拟展示领用部门', 'sourceDisplay': f'DEMO-PA-{company.code}-OUT-{stage}',
            'lines': [{'balanceId': str(stocks[stage + 3].pk), 'quantity': '2'}]}, actor=actor)
        if stage:
            approve_outbound(other.pk, actor=actor, version=other.updated_at)
            other.refresh_from_db()
        if stage == 2:
            post_outbound(other.pk, actor=actor, key=operation_key(number + ':other-post'))


def seed_operations(company, warehouses, locations, stocks, day, actor):
    scope = {'companyId': str(company.pk), 'note': NOTE, 'date': day.isoformat()}
    for stage in range(3):
        prefix = f'{company.pk}:transfer:{stage}'
        doc = create_transfer({**scope, 'fromWarehouseId': str(warehouses[0].pk),
            'toWarehouseId': str(warehouses[1].pk), 'lines': [{'sourceBalanceId': str(stocks[stage].pk),
                'toLocationId': str(locations[1][stage].pk), 'quantity': '2'}]}, actor=actor)
        if stage:
            for action in ('approve', 'prepare'):
                doc = transition_transfer(doc.pk, action, actor=actor, key=operation_key(prefix + ':' + action), version=doc.updated_at)
            doc = dispatch_transfer(doc.pk, actor=actor, key=operation_key(prefix + ':dispatch'), version=doc.updated_at)
        if stage == 2:
            doc = transition_transfer(doc.pk, 'arrive', actor=actor, key=operation_key(prefix + ':arrive'), version=doc.updated_at)
            receive_transfer(doc.pk, actor=actor, key=operation_key(prefix + ':receive'), version=doc.updated_at)

    # Start counts only after shipping and transfers so their baselines remain valid.
    for stage in range(3):
        doc = create_count({**scope, 'warehouseId': str(warehouses[0].pk),
            'scopeDescription': '模拟展示产品盘点', 'balanceIds': [stocks[stage + 3].pk]}, actor=actor)
        if stage:
            doc = start_count(doc.pk, actor=actor, version=doc.updated_at)
            line = doc.lines.get()
            doc = save_counted_quantity(doc.pk, {'lines': [{'id': str(line.pk),
                'countedQuantity': str(line.book_quantity + 1)}]}, actor=actor, version=doc.updated_at)
        if stage == 2:
            confirm_count(doc.pk, actor=actor, key=operation_key(f'{company.pk}:count:{stage}'))
