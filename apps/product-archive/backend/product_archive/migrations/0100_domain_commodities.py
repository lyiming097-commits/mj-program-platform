from django.db import migrations


def split_commodities(apps, schema_editor):
    from product_archive.domains.commodities_v1 import install

    install(schema_editor.connection)


class Migration(migrations.Migration):
    dependencies = [("product_archive", "0099_product_view_lifecycle")]
    operations = [migrations.RunPython(split_commodities)]
