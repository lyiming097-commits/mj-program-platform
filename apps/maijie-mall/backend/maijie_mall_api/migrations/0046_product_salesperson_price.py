from django.db import migrations, models
from django.db.models import F


def backfill_salesperson_price(apps, schema_editor):
    Product = apps.get_model("maijie_mall_api", "Product")
    Product.objects.filter(salesperson_price__isnull=True).update(
        salesperson_price=F("a1_price")
    )


class Migration(migrations.Migration):
    dependencies = [
        ("maijie_mall_api", "0045_product_service_fees"),
    ]

    operations = [
        migrations.AddField(
            model_name="product",
            name="salesperson_price",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=12, null=True),
        ),
        migrations.RunPython(backfill_salesperson_price, migrations.RunPython.noop),
    ]
