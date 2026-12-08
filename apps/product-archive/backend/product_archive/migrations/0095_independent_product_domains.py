from django.db import migrations


def split_domains(apps, schema_editor):
    from product_archive.domains.storage_v1 import install
    install(schema_editor.connection)


class Migration(migrations.Migration):
    dependencies = [('product_archive', '0094_price_change_product_ignored')]
    operations = [migrations.RunPython(split_domains)]
