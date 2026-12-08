import django.db.models.deletion
from django.db import migrations, models


def populate_lot_company(apps, schema_editor):
    alias = schema_editor.connection.alias
    lot_model = apps.get_model('warehouse_inventory', 'InventoryLot')
    lots = lot_model.objects.using(alias).select_related('material').order_by('pk')
    batch = []
    for lot in lots.iterator(chunk_size=1000):
        lot.company_id = lot.material.company_id
        batch.append(lot)
        if len(batch) == 1000:
            lot_model.objects.using(alias).bulk_update(batch, ['company'], batch_size=1000)
            batch.clear()
    if batch:
        lot_model.objects.using(alias).bulk_update(batch, ['company'], batch_size=1000)


class Migration(migrations.Migration):
    dependencies = [
        ('warehouse_companies', '0001_initial'),
        ('warehouse_inventory', '0004_procurement_barcode_lengths'),
        ('warehouse_master_data', '0004_material_company_profiles'),
    ]

    operations = [
        migrations.AddField(
            model_name='inventorylot',
            name='company',
            field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, to='warehouse_companies.warehousecompany'),
        ),
        migrations.RunPython(populate_lot_company, migrations.RunPython.noop),
        migrations.RemoveConstraint(
            model_name='inventorylot',
            name='uq_inventory_lots_mat_fb8e42d6',
        ),
        migrations.AlterField(
            model_name='inventorylot',
            name='company',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='warehouse_companies.warehousecompany'),
        ),
        migrations.AddConstraint(
            model_name='inventorylot',
            constraint=models.UniqueConstraint(fields=('company', 'material', 'batch_no'), name='uq_inventory_lot_company_material'),
        ),
    ]
