from django.db import models
from ..companies.models import CompanyOwned, CompanyRelated
from django.db.models import Q, F
from django.utils import timezone


class WarehouseParameter(CompanyOwned):
    id = models.BigAutoField(primary_key=True)
    module_key = models.CharField(max_length=64, blank=True)
    name = models.CharField(max_length=128, blank=True)
    scope = models.CharField(max_length=128, blank=True, default='当前仓储系统')
    value = models.TextField(blank=True)
    status = models.CharField(max_length=16, blank=True, default='启用')
    icon = models.CharField(max_length=64, blank=True, default='settings-2')
    is_builtin = models.BooleanField(default=False)
    sort_order = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'warehouse_parameters'
        indexes = [
            models.Index(fields=['module_key', 'status', 'sort_order'], name='idx_warehouse_parameter_list'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['company', 'module_key', 'name'], name='uq_warehouse_parameter_name'),
        ]


class InventoryQueryField(CompanyOwned):
    id = models.BigAutoField(primary_key=True)
    field_key = models.CharField(max_length=64, blank=True)
    label = models.CharField(max_length=128, blank=True)
    field_label = models.CharField(max_length=128, blank=True)
    description = models.CharField(max_length=500, blank=True, default='')
    source_key = models.CharField(max_length=64, blank=True, default='')
    enabled = models.BooleanField(default=True)
    sort_order = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'inventory_query_fields'
        indexes = [
            models.Index(fields=['enabled', 'sort_order'], name='idx_inventory_query_field_list'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['company', 'field_key'], name='uq_inventory_query_field_key'),
        ]


class MovementListField(CompanyOwned):
    id = models.BigAutoField(primary_key=True)
    field_key = models.CharField(max_length=64, blank=True)
    label = models.CharField(max_length=128, blank=True)
    description = models.CharField(max_length=500, blank=True, default='')
    source_key = models.CharField(max_length=64, blank=True, default='')
    enabled = models.BooleanField(default=True)
    sort_order = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'movement_list_fields'
        indexes = [
            models.Index(fields=['enabled', 'sort_order'], name='idx_movement_list_field_list'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['company', 'field_key'], name='uq_movement_list_field_key'),
        ]


class DashboardWidget(CompanyOwned):
    id = models.BigAutoField(primary_key=True)
    role_key = models.CharField(max_length=32, blank=True)
    widget_key = models.CharField(max_length=64, blank=True)
    widget_type = models.CharField(max_length=16, blank=True, default='builtin')
    label = models.CharField(max_length=128, blank=True)
    display_value = models.CharField(max_length=128, blank=True, default='0')
    note = models.CharField(max_length=500, blank=True, default='')
    icon = models.CharField(max_length=64, blank=True)
    tone = models.CharField(max_length=32, blank=True, default='blue')
    enabled = models.BooleanField(default=True)
    sort_order = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'dashboard_widgets'
        indexes = [
            models.Index(fields=['role_key', 'enabled', 'sort_order'], name='idx_dashboard_widget_list'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['company', 'role_key', 'widget_key'], name='uq_dashboard_widget_key'),
        ]
