from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("maijie_mall_api", "0033_discount_products"),
    ]

    operations = [
        migrations.AddField(
            model_name="solution",
            name="auxiliary_fees",
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
