from django.db import IntegrityError, models, transaction
from ..companies.models import CompanyOwned, CompanyRelated
from ..application.errors import DomainError
from django.db.models import Q, F
from django.utils import timezone


class InventoryLot(CompanyOwned):
    id = models.BigAutoField(primary_key=True)
    material = models.ForeignKey('warehouse_master_data.Material', on_delete=models.PROTECT, related_name='inventory_lots_material_id')
    batch_no = models.CharField(max_length=128, blank=True)
    barcode = models.CharField(max_length=512, blank=True, default='')
    received_date = models.DateField()
    unit_cost = models.DecimalField(max_digits=22, decimal_places=6, default=0)
    status = models.CharField(max_length=16, blank=True, default='有效')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'inventory_lots'
        indexes = [
            models.Index(fields=['received_date'], name='idx_inventory_lots_received'),
            models.Index(fields=['barcode'], name='idx_inventory_lots_barcode'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['company', 'material', 'batch_no'], name='uq_inventory_lot_company_material'),
            models.CheckConstraint(condition=Q(unit_cost__gte=0), name='ck_inventory_lots_cos_8e7c5f0e'),
        ]


class InventoryBalance(CompanyRelated):
    id = models.BigAutoField(primary_key=True)
    material = models.ForeignKey('warehouse_master_data.Material', on_delete=models.PROTECT, related_name='inventory_balances_material_id')
    lot = models.ForeignKey('warehouse_inventory.InventoryLot', on_delete=models.PROTECT, related_name='inventory_balances_lot_id')
    warehouse = models.ForeignKey('warehouse_master_data.Warehouse', on_delete=models.PROTECT, related_name='inventory_balances_warehouse_id')
    location = models.ForeignKey('warehouse_master_data.WarehouseLocation', on_delete=models.PROTECT, related_name='inventory_balances_location_id')
    on_hand_quantity = models.DecimalField(max_digits=20, decimal_places=6, default=0)
    locked_quantity = models.DecimalField(max_digits=20, decimal_places=6, default=0)
    business_reserved_quantity = models.DecimalField(max_digits=20, decimal_places=6, default=0)
    safety_quantity = models.DecimalField(max_digits=20, decimal_places=6, default=0, editable=False)
    status = models.CharField(max_length=24, blank=True, default='正常')
    last_movement_at = models.DateTimeField(null=True, blank=True)
    recent_trend = models.DecimalField(max_digits=20, decimal_places=6, default=0)
    movement_count_30d = models.IntegerField(default=0)
    row_version = models.BigIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'inventory_balances'
        indexes = [
            models.Index(fields=['warehouse', 'status'], name='idx_inventory_balance_88c25352'),
            models.Index(fields=['material'], name='idx_inventory_balance_material'),
            models.Index(fields=['location', 'lot'], name='idx_inventory_balance_cc866da0'),
            models.Index(fields=['last_movement_at'], name='idx_inventory_balance_e58fc790'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['material', 'warehouse', 'location', 'lot'], name='uq_inventory_balance_dimension'),
            models.CheckConstraint(condition=Q(on_hand_quantity__gte=0), name='ck_inventory_balance_on_hand'),
            models.CheckConstraint(condition=Q(locked_quantity__gte=0), name='ck_inventory_balance_locked'),
            models.CheckConstraint(condition=Q(locked_quantity__lte=F('on_hand_quantity')), name='ck_inventory_balance__7ceb0a30'),
            models.CheckConstraint(condition=Q(business_reserved_quantity__gte=0), name='ck_balance_reserved_nonnegative'),
            models.CheckConstraint(condition=Q(on_hand_quantity__gte=F('locked_quantity') + F('business_reserved_quantity')), name='ck_balance_total_held'),
            models.CheckConstraint(condition=Q(safety_quantity__gte=0), name='ck_inventory_balance_safety'),
        ]


def ensure_balance(*, material_id, lot_id, warehouse_id, location_id):
    from ..companies.scope import assert_same_company
    from warehouse_management_api.master_data.models import Warehouse
    try:
        warehouse = Warehouse.objects.get(pk=warehouse_id)
        lot = InventoryLot.objects.select_related('material').get(pk=lot_id, material_id=material_id)
    except (Warehouse.DoesNotExist, InventoryLot.DoesNotExist):
        raise DomainError("库存批次或仓库不存在", code="INVENTORY_DIMENSION_MISMATCH") from None
    assert_same_company(warehouse, lot)
    from ..master_data.warehouses import WarehouseLocation
    if not WarehouseLocation.objects.filter(pk=location_id, warehouse_id=warehouse_id).exists():
        raise DomainError("库存批次或库位归属错误", code="INVENTORY_DIMENSION_MISMATCH")
    dimensions = dict(material_id=material_id, lot_id=lot_id, warehouse_id=warehouse_id, location_id=location_id)
    try:
        with transaction.atomic():
            balance, _ = InventoryBalance.objects.get_or_create(**dimensions)
            return balance
    except IntegrityError:
        return InventoryBalance.objects.get(**dimensions)
