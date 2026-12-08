from django.db import models
from django.db.models import Q, F
from ...shared.models import Record, LedgerRecord, ItemFields, ref, stock_quantity as qty

class WarehouseReservationOwner(LedgerRecord):
    task = ref('ProductionSource')
    product = ref('SourceProduct')
    owner_key = models.CharField(max_length=160)
    split_key = models.CharField(max_length=128, blank=True)
    source_signature = models.CharField(max_length=64)
    remote_id = models.CharField(max_length=64, blank=True)
    remote_version = models.PositiveBigIntegerField(default=0)
    status = models.CharField(max_length=32, default='pending')
    facts = models.JSONField(default=dict)

    class Meta(LedgerRecord.Meta):
        db_table = 'warehouse_reservation_owners'
        constraints = LedgerRecord.Meta.constraints + [models.UniqueConstraint(fields=['ledger', 'owner_key'], name='warehouse_reservation_owner_key')]


class WarehouseMaterialIdentity(Record):
    """Verified external identity only; never an inventory balance or authorization cache.

    No public writer is enabled until a versioned warehouse adapter is installed.
    """
    item = ref('Item')
    item_code = models.CharField(max_length=128)
    unit = models.CharField(max_length=32)
    company_external_id = models.CharField(max_length=128)
    warehouse_external_id = models.CharField(max_length=128)
    material_external_id = models.CharField(max_length=128)
    source_revision = models.PositiveBigIntegerField()
    source_signature = models.CharField(max_length=128)
    is_current = models.BooleanField(default=True)

    class Meta(Record.Meta):
        db_table = 'warehouse_material_identities'
        constraints = [models.UniqueConstraint(
            fields=['company_external_id', 'warehouse_external_id', 'material_external_id', 'source_revision'],
            name='material_identity_revision')]
