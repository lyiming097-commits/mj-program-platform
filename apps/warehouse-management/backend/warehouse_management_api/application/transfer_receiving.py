"""Create a destination-owned lot without merging unrelated companies' stock."""
from django.db import IntegrityError, transaction

from ..inventory.models import InventoryLot
from .errors import DomainError


def receiving_lot(line):
    if line.to_lot_id:
        return line.to_lot
    batch = f'TRANSFER-{line.transfer_order_id}-{line.pk}'
    try:
        with transaction.atomic():
            lot = InventoryLot.objects.create(company=line.transfer_order.to_warehouse.company,
                material=line.material, batch_no=batch,
                received_date=line.lot.received_date, unit_cost=line.lot.unit_cost, status='有效')
    except IntegrityError as error:
        raise DomainError('目标调拨批次号已存在，请联系管理员核对，未增加库存',
                          code='TARGET_BATCH_CONFLICT', status_code=409) from error
    line.to_lot = lot
    line.save(update_fields=['to_lot'])
    return lot
