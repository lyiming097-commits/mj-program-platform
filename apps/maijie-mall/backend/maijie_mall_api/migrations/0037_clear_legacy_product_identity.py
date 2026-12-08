from django.db import migrations


def clear_legacy_product_identity(apps, schema_editor):
    Product = apps.get_model("maijie_mall_api", "Product")
    legacy_filter = {"kingdee_code__iregex": r"^(SRC|PROD)-"}
    Product.objects.filter(**legacy_filter).update(kingdee_code="")
    # These values were generated from the removed source product code. Keep
    # the local SKU field for independently managed products, but do not leave
    # the old product identity in rows that still carry it.
    # ``sku`` is nullable and unique; using an empty string would make all
    # cleaned rows collide with the existing empty-SKU row.
    Product.objects.filter(sku__iregex=r"^(SRC|PROD)-").update(sku=None)


class Migration(migrations.Migration):
    dependencies = [
        ("maijie_mall_api", "0036_product_commodity_info"),
    ]

    operations = [
        migrations.RunPython(clear_legacy_product_identity, migrations.RunPython.noop),
    ]
