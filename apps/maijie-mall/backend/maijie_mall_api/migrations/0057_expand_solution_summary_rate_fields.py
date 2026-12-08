from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("maijie_mall_api", "0056_opportunity_own_product_a1_total"),
    ]

    operations = [
        migrations.AlterField(
            model_name="solution",
            name="budget_discount_rate",
            field=models.DecimalField(decimal_places=4, default=0, max_digits=14),
        ),
        migrations.AlterField(
            model_name="solution",
            name="dealer_margin_rate",
            field=models.DecimalField(decimal_places=4, default=0, max_digits=14),
        ),
        migrations.AlterField(
            model_name="solution",
            name="sales_margin_rate",
            field=models.DecimalField(decimal_places=4, default=0, max_digits=14),
        ),
    ]
