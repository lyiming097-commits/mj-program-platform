from django.db import migrations, models
import django.db.models.deletion


def set_existing_representative_products(apps, schema_editor):
    Commodity = apps.get_model("product_archive", "ProductArchiveCommodity")
    Binding = apps.get_model("product_archive", "ProductArchiveCommodityProduct")

    first_product_by_commodity = {}
    bindings = Binding.objects.filter(
        is_active=True,
        product__deleted_at__isnull=True,
    ).order_by("commodity_id", "sort_order", "id")
    for binding in bindings.iterator():
        first_product_by_commodity.setdefault(binding.commodity_id, binding.product_id)

    commodities = list(
        Commodity.objects.filter(
            pk__in=first_product_by_commodity,
            representative_product_id__isnull=True,
        )
    )
    for commodity in commodities:
        commodity.representative_product_id = first_product_by_commodity[commodity.pk]
    if commodities:
        Commodity.objects.bulk_update(
            commodities,
            ["representative_product"],
            batch_size=500,
        )


class Migration(migrations.Migration):
    dependencies = [
        ("product_archive", "0055_rename_product_attribute_star"),
    ]

    operations = [
        migrations.AddField(
            model_name="productarchivecommodity",
            name="representative_product",
            field=models.ForeignKey(
                blank=True,
                db_column="representative_product_id",
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="represented_commodities",
                to="product_archive.productarchiveproduct",
            ),
        ),
        migrations.RunPython(
            set_existing_representative_products,
            migrations.RunPython.noop,
        ),
    ]
