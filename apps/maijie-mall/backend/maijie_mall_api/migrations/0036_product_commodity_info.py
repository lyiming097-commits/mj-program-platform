from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("maijie_mall_api", "0035_product_archive_identity_cleanup"),
    ]

    operations = [
        migrations.AddField(
            model_name="product",
            name="commodity_info",
            field=models.JSONField(blank=True, null=True),
        ),
    ]
