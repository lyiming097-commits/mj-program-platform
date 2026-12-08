from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("product_archive", "0030_bind_base_bom_status_to_recycle_bin"),
    ]

    operations = [
        migrations.AddField(
            model_name="productarchivebasebommaterial",
            name="new_material_code",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.AddField(
            model_name="productarchivebasebommaterial",
            name="material_full_name",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
        migrations.AddField(
            model_name="productarchivebasebommaterial",
            name="material_short_name",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
        migrations.AddField(
            model_name="productarchivebasebommaterial",
            name="material_material",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
        migrations.AddField(
            model_name="productarchivebasebommaterial",
            name="net_weight",
            field=models.DecimalField(blank=True, decimal_places=6, max_digits=18, null=True),
        ),
        migrations.AddField(
            model_name="productarchivebasebommaterial",
            name="gross_weight",
            field=models.DecimalField(blank=True, decimal_places=6, max_digits=18, null=True),
        ),
        migrations.AddField(
            model_name="productarchivebasebommaterial",
            name="unit_volume",
            field=models.DecimalField(blank=True, decimal_places=6, max_digits=18, null=True),
        ),
        migrations.AddField(
            model_name="productarchivebasebommaterial",
            name="finished_volume",
            field=models.DecimalField(blank=True, decimal_places=6, max_digits=18, null=True),
        ),
        migrations.AddField(
            model_name="productarchivebasebommaterial",
            name="timed_work_hours",
            field=models.DecimalField(blank=True, decimal_places=6, max_digits=18, null=True),
        ),
        migrations.AddField(
            model_name="productarchivebasebommaterial",
            name="timed_work_price",
            field=models.DecimalField(blank=True, decimal_places=6, max_digits=18, null=True),
        ),
        migrations.AddField(
            model_name="productarchivebasebommaterial",
            name="piece_work_hours",
            field=models.DecimalField(blank=True, decimal_places=6, max_digits=18, null=True),
        ),
        migrations.AddField(
            model_name="productarchivebasebommaterial",
            name="piece_work_price",
            field=models.DecimalField(blank=True, decimal_places=6, max_digits=18, null=True),
        ),
    ]
