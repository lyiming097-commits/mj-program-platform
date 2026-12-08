from django.db import migrations, models
from django.db.models import F


def backfill_category_sources(apps, schema_editor):
    Category = apps.get_model("maijie_mall_api", "Category")
    Product = apps.get_model("maijie_mall_api", "Product")

    Category.objects.all().update(display_order=F("sort_order"))

    # Only the category branch actually used by an archive-synchronised
    # product is marked as sourced.  Existing local mall-only branches remain
    # movable when this migration reaches a live deployment.
    source_ids = set(Product.objects.filter(source_product_id__isnull=False).values_list("category_id", flat=True))
    parent_by_id = dict(Category.objects.values_list("id", "parent_id"))
    pending = list(source_ids)
    while pending:
        parent_id = parent_by_id.get(pending.pop())
        if parent_id and parent_id not in source_ids:
            source_ids.add(parent_id)
            pending.append(parent_id)
    if source_ids:
        Category.objects.filter(id__in=source_ids).update(
            source_origin="product_archive",
            source_sort_order=F("sort_order"),
        )


class Migration(migrations.Migration):
    dependencies = [("maijie_mall_api", "0028_backfill_temp_product_legacy_fields")]

    operations = [
        migrations.AddField(
            model_name="category",
            name="source_sort_order",
            field=models.IntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="category",
            name="display_order",
            field=models.DecimalField(decimal_places=6, default=0, max_digits=20),
        ),
        migrations.AddField(
            model_name="category",
            name="source_origin",
            field=models.CharField(default="local", max_length=20),
        ),
        migrations.RunPython(backfill_category_sources, migrations.RunPython.noop),
    ]
