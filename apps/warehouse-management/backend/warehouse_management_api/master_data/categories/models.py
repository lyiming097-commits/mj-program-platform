from django.db import models


class MaterialCategory(models.Model):
    code = models.CharField(max_length=120, unique=True)
    name = models.CharField(max_length=128)
    parent = models.ForeignKey('self', null=True, blank=True, on_delete=models.PROTECT, related_name='children')
    sort_order = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=16, default='启用', choices=[('启用', '启用'), ('停用', '停用')])
    number_counter = models.PositiveBigIntegerField(default=0, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = 'warehouse_master_data'
        db_table = 'material_categories'
        ordering = ['sort_order', 'code', 'pk']
        constraints = [models.CheckConstraint(condition=~models.Q(pk=models.F('parent_id')), name='ck_material_category_no_self')]
