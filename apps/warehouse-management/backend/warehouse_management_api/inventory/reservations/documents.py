"""Create real, unapproved warehouse documents from already-validated allocations."""
from collections import defaultdict
from django.utils import timezone
from ...application.common import creator, record_event
from ...application.contracts import document_no
from ...operations.models import OutboundOrder, OutboundOrderLine, OutboundOrderEvent, TransferOrder, TransferOrderLine, TransferOrderEvent


def create_documents(reservation, allocations, actor):
    groups = defaultdict(list)
    for allocation, target in allocations:
        if target is None and reservation.purpose == 'production':
            continue
        groups[(allocation.balance.warehouse_id, target.pk if target else None)].append((allocation, target))
    for (_, target_id), entries in groups.items():
        stock = entries[0][0].balance
        common = {'document_no': document_no('DB' if target_id else 'CK'), 'status': '待审核',
            'total_quantity': sum(entry.quantity for entry, _ in entries), 'item_count': len(entries),
            'note': '采购备料领用：' + reservation.task_number, **creator(actor)}
        if target_id:
            target = entries[0][1]
            doc = TransferOrder.objects.create(company=stock.warehouse.company, from_warehouse=stock.warehouse,
                to_warehouse=target.warehouse, planned_date=timezone.localdate(), transfer_type='采购备料调拨', **common)
        else:
            doc = OutboundOrder.objects.create(company=stock.warehouse.company, warehouse=stock.warehouse,
                document_date=timezone.localdate(), outbound_type='其他出库', source_valid=True,
                source_display='采购备料领用', source_document_id=str(reservation.task_id), task_no=reservation.task_number, **common)
        for index, (allocation, target) in enumerate(entries, 1):
            stock = allocation.balance
            values = {'line_no': index, 'material': stock.material, 'material_code': stock.material.code,
                'material_name': stock.material.name, 'specification': stock.material.specification,
                'unit': stock.material.unit, 'lot': stock.lot, 'batch_no': stock.lot.batch_no, 'quantity': allocation.quantity}
            if target_id:
                line = TransferOrderLine.objects.create(transfer_order=doc, source_balance=stock, from_location=stock.location,
                    to_location=target, to_material=stock.material, to_material_code=stock.material.code,
                    to_material_name=stock.material.name, to_specification=stock.material.specification,
                    to_unit=stock.material.unit, to_lot=None if target.warehouse.company_id != stock.warehouse.company_id else stock.lot,
                    source_unit_cost=stock.lot.unit_cost, **values)
                allocation.transfer_line = line
            else:
                line = OutboundOrderLine.objects.create(outbound_order=doc, balance=stock, location=stock.location,
                    barcode=stock.lot.barcode, **values)
                allocation.outbound_line = line
            allocation.save(update_fields=['outbound_line', 'transfer_line'])
        model, relation = (TransferOrderEvent, 'transfer_order') if target_id else (OutboundOrderEvent, 'outbound_order')
        record_event(model, relation, doc, actor, '采购备料预留生成待审核单据；双方确认前不可办理，尚未扣减库存', after='待审核')
