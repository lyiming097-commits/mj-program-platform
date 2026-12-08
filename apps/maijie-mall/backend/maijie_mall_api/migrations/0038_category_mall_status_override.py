from django.db import migrations, models


def preserve_existing_disabled_categories(apps, schema_editor):
    Category = apps.get_model("maijie_mall_api", "Category")
    # Categories disabled before the explicit override field existed should
    # keep their current mall visibility after the next archive sync.
    Category.objects.filter(
        source_origin="product_archive",
        status="inactive",
    ).update(mall_status_override="inactive")


class Migration(migrations.Migration):
    dependencies = [
        ("maijie_mall_api", "0037_clear_legacy_product_identity"),
    ]

    operations = [
        migrations.AddField(
            model_name="category",
            name="mall_status_override",
            field=models.CharField(blank=True, default="", max_length=20),
        ),
        migrations.RunPython(preserve_existing_disabled_categories, migrations.RunPython.noop),
    ]
