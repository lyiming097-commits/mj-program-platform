from django.db import migrations


def split_parameter_templates(apps, schema_editor):
    from product_archive.domains.parameters_v1 import install

    install(schema_editor.connection)


class Migration(migrations.Migration):
    dependencies = [("product_archive", "0100_domain_commodities")]
    operations = [migrations.RunPython(split_parameter_templates)]
