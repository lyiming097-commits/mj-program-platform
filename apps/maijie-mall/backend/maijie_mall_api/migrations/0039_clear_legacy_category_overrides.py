from django.db import migrations


def clear_legacy_category_overrides(apps, schema_editor):
    Category = apps.get_model("maijie_mall_api", "Category")
    Category.objects.filter(source_origin="legacy").update(mall_status_override="")


class Migration(migrations.Migration):
    dependencies = [
        ("maijie_mall_api", "0038_category_mall_status_override"),
    ]

    operations = [
        migrations.RunPython(clear_legacy_category_overrides, migrations.RunPython.noop),
    ]
