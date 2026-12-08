# Global material catalog; company-specific default warehouse lives in this profile.
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('warehouse_companies', '0001_initial'),
        ('warehouse_master_data', '0003_procurement_barcode_lengths'),
    ]

    operations = [
        migrations.CreateModel(
            name='MaterialCompanyProfile',
            fields=[
                ('id', models.BigAutoField(primary_key=True, serialize=False)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('company', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='warehouse_companies.warehousecompany')),
                ('default_warehouse', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='material_company_profiles', to='warehouse_master_data.warehouse')),
                ('material', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='company_profiles', to='warehouse_master_data.material')),
            ],
            options={'db_table': 'material_company_profiles'},
        ),
        migrations.AddConstraint(
            model_name='materialcompanyprofile',
            constraint=models.UniqueConstraint(fields=('company', 'material'), name='uq_material_profile_company'),
        ),
    ]
