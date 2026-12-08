from django.db import migrations


def seed(apps, schema_editor):
    Account = apps.get_model('procurement_management_api', 'SettlementAccount')
    for code, name in [('1123', '预付账款'), ('2202', '应付账款'), ('2241', '其他应付款')]:
        Account.objects.get_or_create(code=code, defaults={'name': name, 'kind': 'current', 'created_by_user_id': 'migration:settlement-v3'})


class Migration(migrations.Migration):
    dependencies = [('procurement_management_api', '0105_settlement_v3')]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
