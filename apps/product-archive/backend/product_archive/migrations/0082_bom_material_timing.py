from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("product_archive", "0081_price_stage_sources")]

    operations = [
        migrations.AddField(
            model_name="productarchivebasebommaterial",
            name="part_cycle_days",
            field=models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True),
        ),
        migrations.AddField(
            model_name="productarchivebasebommaterial",
            name="processing_time_hours",
            field=models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True),
        ),
    ]
