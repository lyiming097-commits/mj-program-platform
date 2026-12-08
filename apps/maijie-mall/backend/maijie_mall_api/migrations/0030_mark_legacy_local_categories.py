from django.db import migrations


def mark_legacy_local_categories(apps, schema_editor):
    Category = apps.get_model("maijie_mall_api", "Category")
    # Before the archive/source distinction was introduced, the old category
    # tree was stored as local and disabled. It has no product references in
    # the live data and must not be presented as a mall-created category.
    Category.objects.filter(source_origin="local", status="inactive").update(
        source_origin="legacy",
    )


class Migration(migrations.Migration):
    dependencies = [("maijie_mall_api", "0029_category_mall_display_order")]

    operations = [
        migrations.RunPython(mark_legacy_local_categories, migrations.RunPython.noop),
    ]
