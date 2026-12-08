from django.db import models
from ..companies.models import CompanyOwned
from django.db.models import Q, F
from django.utils import timezone
from ..application.errors import DomainError


class Material(models.Model):
    id = models.BigAutoField(primary_key=True)
    code = models.CharField(max_length=128)
    name = models.CharField(max_length=255, blank=True)
    category = models.CharField(max_length=64, blank=True)
    category_node = models.ForeignKey('warehouse_master_data.MaterialCategory', null=True, blank=True, on_delete=models.PROTECT, related_name='materials')
    creation_key = models.UUIDField(null=True, blank=True, unique=True, editable=False)
    creation_signature = models.CharField(max_length=64, blank=True, default='', editable=False)
    specification = models.CharField(max_length=500, blank=True, default='')
    unit = models.CharField(max_length=32, blank=True)
    common_unit = models.CharField(max_length=32, blank=True, default='')
    safety_stock = models.DecimalField(max_digits=20, decimal_places=6, default=0, editable=False)
    minimum_stock = models.DecimalField(max_digits=20, decimal_places=6, default=0, editable=False)
    maximum_stock = models.DecimalField(max_digits=20, decimal_places=6, default=0, editable=False)
    status = models.CharField(max_length=16, blank=True, default='启用')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'materials'
        indexes = [
            models.Index(fields=['category', 'status'], name='idx_materials_category_status'),
            models.Index(fields=['name'], name='idx_materials_name'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['code'], condition=~Q(code=''), name='uq_materials_global_code'),
            models.CheckConstraint(condition=Q(safety_stock__gte=0), name='ck_materials_safety_n_b11f3e72'),
            models.CheckConstraint(condition=Q(minimum_stock__gte=0), name='ck_materials_minimum__c5fa6dc0'),
            models.CheckConstraint(condition=Q(maximum_stock__gte=0), name='ck_materials_maximum__ed9086eb'),
            models.CheckConstraint(condition=(Q(maximum_stock=0) | Q(maximum_stock__gte=F('minimum_stock'))), name='ck_materials_stock_range'),
        ]

    def save(self, *args, **kwargs):
        if not str(self.code or '').strip():
            previous = type(self).objects.filter(pk=self.pk).values_list('code', flat=True).first() if self.pk else None
            if self._state.adding or previous != self.code:
                raise DomainError('物料编码不能为空', code='INVALID_MATERIAL_CODE')
        return super().save(*args, **kwargs)


class MaterialCompanyProfile(CompanyOwned):
    id = models.BigAutoField(primary_key=True)
    material = models.ForeignKey(Material, on_delete=models.CASCADE, related_name='company_profiles')
    default_warehouse = models.ForeignKey(
        'warehouse_master_data.Warehouse', on_delete=models.SET_NULL,
        related_name='material_company_profiles', null=True, blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'material_company_profiles'
        constraints = [
            models.UniqueConstraint(fields=['company', 'material'], name='uq_material_profile_company'),
        ]


class MaterialTreeRelation(models.Model):
    id = models.BigAutoField(primary_key=True)
    parent_material = models.ForeignKey('warehouse_master_data.Material', on_delete=models.CASCADE, related_name='material_tree_relations_parent_material_id')
    component_material = models.ForeignKey('warehouse_master_data.Material', on_delete=models.PROTECT, related_name='material_tree_relations_component_material_id')
    sort_order = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'material_tree_relations'
        indexes = [
            models.Index(fields=['parent_material', 'sort_order'], name='idx_material_tree_parent_sort'),
            models.Index(fields=['component_material'], name='idx_material_tree_component'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['parent_material', 'component_material'], name='uq_material_tree_edge'),
            models.CheckConstraint(condition=~Q(parent_material_id=F('component_material_id')), name='ck_material_tree_no_self'),
        ]
