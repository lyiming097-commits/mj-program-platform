from django.db import models
from ..companies.models import CompanyOwned, CompanyRelated
from django.db.models import Q, F
from django.utils import timezone


class Warehouse(CompanyOwned):
    id = models.BigAutoField(primary_key=True)
    code = models.CharField(max_length=64, blank=True)
    name = models.CharField(max_length=255, blank=True)
    warehouse_type = models.CharField(max_length=64, blank=True)
    location_description = models.CharField(max_length=255, blank=True, default='')
    capacity = models.DecimalField(max_digits=20, decimal_places=6, default=0)
    manager_user_id = models.CharField(max_length=64, null=True, blank=True)
    manager_name = models.CharField(max_length=128, blank=True, default='')
    status = models.CharField(max_length=16, blank=True, default='在用')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'warehouses'
        indexes = [
            models.Index(fields=['status'], name='idx_warehouses_status'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['company', 'code'], name='uq_warehouses_code'),
            models.UniqueConstraint(fields=['company', 'name'], name='uq_warehouses_name'),
            models.CheckConstraint(condition=Q(capacity__gte=0), name='ck_warehouses_capacit_36e99f05'),
        ]


class WarehouseLocation(CompanyRelated):
    id = models.BigAutoField(primary_key=True)
    warehouse = models.ForeignKey('warehouse_master_data.Warehouse', on_delete=models.PROTECT, related_name='warehouse_locations_warehouse_id')
    code = models.CharField(max_length=64, blank=True)
    zone = models.CharField(max_length=64, blank=True, default='')
    category = models.CharField(max_length=128, blank=True, default='')
    carrier = models.CharField(max_length=128, blank=True, default='')
    allocation_strategy = models.CharField(max_length=255, blank=True, default='')
    smart_features = models.CharField(max_length=255, blank=True, default='')
    picking_route = models.CharField(max_length=255, blank=True, default='')
    capacity = models.DecimalField(max_digits=20, decimal_places=6, default=0)
    occupied = models.DecimalField(max_digits=20, decimal_places=6, default=0)
    status = models.CharField(max_length=16, blank=True, default='在用')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'warehouse_locations'
        indexes = [
            models.Index(fields=['status'], name='idx_locations_status'),
            models.Index(fields=['warehouse', 'zone'], name='idx_locations_warehouse_zone'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['warehouse', 'code'], name='uq_locations_warehouse_code'),
            models.CheckConstraint(condition=Q(capacity__gte=0), name='ck_locations_capacity_77cec02f'),
            models.CheckConstraint(condition=Q(occupied__gte=0), name='ck_locations_occupied_bc9c0bb0'),
        ]
