from django.db import migrations


def clear_contract_list(apps, schema_editor):
    contract_model = apps.get_model("crm_api", "CrmContract")
    contract_model.objects.all().delete()


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0027_backfill_contract_product_lines"),
    ]

    operations = [
        migrations.RunPython(clear_contract_list, migrations.RunPython.noop),
    ]
