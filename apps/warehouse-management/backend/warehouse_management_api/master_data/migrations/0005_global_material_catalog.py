from django.db import migrations, models

from ._global_materials import apply_merge


class Migration(migrations.Migration):
    dependencies = [
        ('warehouse_inventory', '0005_inventory_lot_company'),
        ('warehouse_master_data', '0004_material_company_profiles'),
        ('warehouse_operations', '0019_cross_company_transfers'),
        ('warehouse_source_documents', '0013_procurement_collaboration'),
        ('warehouse_procurement', '0002_procurement_read_api'),
    ]

    operations = [
        # Identity merges are intentionally irreversible; restore the verified backup.
        migrations.RunPython(apply_merge),
        migrations.RemoveConstraint(model_name='material', name='uq_materials_code'),
        migrations.RemoveField(model_name='material', name='company'),
        migrations.RemoveField(model_name='material', name='default_warehouse'),
        migrations.AlterField(model_name='material', name='code', field=models.CharField(max_length=128)),
        migrations.AddConstraint(model_name='material', constraint=models.UniqueConstraint(
            condition=~models.Q(code=''), fields=('code',), name='uq_materials_global_code')),
    ]
