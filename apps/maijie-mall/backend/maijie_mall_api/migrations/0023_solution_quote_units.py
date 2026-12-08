from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("maijie_mall_api", "0022_product_archive_identity_fields")]

    operations = [
        migrations.AddField(
            model_name="solution",
            name="quote_units",
            field=models.JSONField(blank=True, default=list),
        ),
    ]
