from django.db import migrations


def initialize(apps, schema_editor):
    import sys
    from procurement_management_api.supplier_relations.supply_history import backfill
    print("供应商供货关系初始化:", backfill(apps), file=sys.stderr)


class Migration(migrations.Migration):
    dependencies = [("procurement_management_api", "0044_supplier_supply_relations")]
    operations = [migrations.RunPython(initialize, migrations.RunPython.noop)]
