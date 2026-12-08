from django.db import migrations


def update_module_settings(apps, schema_editor):
    from product_archive.domains.settings_v2 import install
    install(apps, schema_editor)


class Migration(migrations.Migration):
    dependencies = [('product_archive', '0095_independent_product_domains')]
    operations = [migrations.RunPython(update_module_settings)]
