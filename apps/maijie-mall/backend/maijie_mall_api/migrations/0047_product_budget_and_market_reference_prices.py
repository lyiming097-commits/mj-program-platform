from django.db import migrations, models
from django.db.models import F


def preserve_legacy_guide_price(apps, schema_editor):
    Product = apps.get_model("maijie_mall_api", "Product")
    # guide_price was sourced from the archive market-reference tier before
    # budget and market-reference prices became separate catalog fields.
    Product.objects.filter(market_reference_price__isnull=True).update(
        market_reference_price=F("guide_price")
    )


class Migration(migrations.Migration):
    dependencies = [
        ("maijie_mall_api", "0046_product_salesperson_price"),
    ]

    operations = [
        migrations.AddField(
            model_name="product",
            name="budget_price",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=12, null=True),
        ),
        migrations.AddField(
            model_name="product",
            name="market_reference_price",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=12, null=True),
        ),
        migrations.RunPython(preserve_legacy_guide_price, migrations.RunPython.noop),
    ]
