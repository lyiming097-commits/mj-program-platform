from django.db import migrations


def split_certificates(apps, schema_editor):
    from product_archive.domains.certificate_storage_v1 import install

    install(schema_editor.connection)


class Migration(migrations.Migration):
    dependencies = [("product_archive", "0101_domain_parameters")]
    operations = [migrations.RunPython(split_certificates)]
