from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("product_archive", "0025_remove_standard_bom_stop_explosion"),
    ]

    operations = [
        migrations.AlterField(
            model_name="productarchivestandardbomnode",
            name="quantity",
            field=models.DecimalField(decimal_places=6, default=1, max_digits=16),
        ),
        migrations.AddField(
            model_name="productarchivestandardbomnode",
            name="source_level",
            field=models.CharField(blank=True, max_length=32),
        ),
        migrations.AddField(
            model_name="productarchivestandardbomnode",
            name="auxiliary_property",
            field=models.CharField(blank=True, max_length=500),
        ),
        migrations.AddField(
            model_name="productarchivestandardbomnode",
            name="material_property",
            field=models.CharField(blank=True, max_length=64),
        ),
        migrations.AddField(
            model_name="productarchivestandardbomnode",
            name="base_unit_quantity",
            field=models.DecimalField(blank=True, decimal_places=6, max_digits=20, null=True),
        ),
        migrations.AddField(
            model_name="productarchivestandardbomnode",
            name="usage_quantity",
            field=models.DecimalField(blank=True, decimal_places=6, max_digits=20, null=True),
        ),
        migrations.AddField(
            model_name="productarchivestandardbomnode",
            name="common_unit",
            field=models.CharField(blank=True, max_length=64),
        ),
        migrations.AddField(
            model_name="productarchivestandardbomnode",
            name="common_quantity",
            field=models.DecimalField(blank=True, decimal_places=6, max_digits=20, null=True),
        ),
        migrations.AddField(
            model_name="productarchivestandardbomnode",
            name="effective_date",
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="productarchivestandardbomnode",
            name="expiry_date",
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="productarchivestandardbomnode",
            name="plan_percentage",
            field=models.DecimalField(blank=True, decimal_places=6, max_digits=12, null=True),
        ),
        migrations.AddField(
            model_name="productarchivestandardbomnode",
            name="scrap_rate",
            field=models.DecimalField(blank=True, decimal_places=6, max_digits=12, null=True),
        ),
        migrations.AddField(
            model_name="productarchivestandardbomnode",
            name="position_number",
            field=models.CharField(blank=True, max_length=255),
        ),
        migrations.AddField(
            model_name="productarchivestandardbomnode",
            name="blank_size",
            field=models.CharField(blank=True, max_length=500),
        ),
        migrations.AddField(
            model_name="productarchivestandardbomnode",
            name="blank_quantity",
            field=models.DecimalField(blank=True, decimal_places=6, max_digits=20, null=True),
        ),
        migrations.AddField(
            model_name="productarchivestandardbomnode",
            name="child_item_type",
            field=models.CharField(blank=True, max_length=64),
        ),
        migrations.AddField(
            model_name="productarchivestandardbomnode",
            name="operation_number",
            field=models.CharField(blank=True, max_length=128),
        ),
        migrations.AddField(
            model_name="productarchivestandardbomnode",
            name="operation_name",
            field=models.CharField(blank=True, max_length=255),
        ),
        migrations.AddField(
            model_name="productarchivestandardbomnode",
            name="workstation",
            field=models.CharField(blank=True, max_length=255),
        ),
        migrations.AddField(
            model_name="productarchivestandardbomnode",
            name="issue_warehouse",
            field=models.CharField(blank=True, max_length=255),
        ),
        migrations.AddField(
            model_name="productarchivestandardbomnode",
            name="critical_part_flag",
            field=models.CharField(blank=True, max_length=32),
        ),
        migrations.AddField(
            model_name="productarchivestandardbomnode",
            name="usage_status",
            field=models.CharField(blank=True, max_length=64),
        ),
        migrations.AddField(
            model_name="productarchivestandardbomnode",
            name="disabled_flag",
            field=models.CharField(blank=True, max_length=32),
        ),
        migrations.AddField(
            model_name="productarchivestandardbomnode",
            name="remark_1",
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name="productarchivestandardbomnode",
            name="remark_2",
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name="productarchivestandardbomnode",
            name="remark_3",
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name="productarchivestandardbomnode",
            name="backflush_flag",
            field=models.CharField(blank=True, max_length=32),
        ),
        migrations.AddField(
            model_name="productarchivestandardbomnode",
            name="skip_level_flag",
            field=models.CharField(blank=True, max_length=32),
        ),
        migrations.AddField(
            model_name="productarchivestandardbomnode",
            name="substitute_relation_flag",
            field=models.CharField(blank=True, max_length=32),
        ),
        migrations.AddField(
            model_name="productarchivestandardbomnode",
            name="source_payload",
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
