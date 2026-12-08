from django.db import migrations, models


def migrate_plans(apps, schema_editor):
    Setting = apps.get_model('crm_api', 'CrmSalesOrgSetting')
    Snapshot = apps.get_model('crm_api', 'CrmAdministrativeRegionSnapshot')
    original = Setting.objects.filter(setting_key='default').first()
    if not original or Setting.objects.filter(setting_key='sales-territories').exists():
        return
    plans = {}
    snapshot = Snapshot.objects.filter(source='auth').first()
    provinces = {row['name']: row['code'] for row in snapshot.items} if snapshot else {}
    for region in original.items:
        for department in region.get('departments', []):
            for uid, names in department.get('memberPlannedRegions', {}).items():
                for name in names:
                    if name not in provinces:
                        raise RuntimeError(f'旧规划省份未匹配后台目录：{name}')
                    plans.setdefault(uid, set()).add(provinces[name])
    if plans:
        Setting.objects.create(setting_key='sales-territories', items=[
            {'userId': uid, 'regionCodes': sorted(codes), 'regionRevision': snapshot.revision}
            for uid, codes in sorted(plans.items())
        ], created_by='migration-0077', updated_by='migration-0077')


class Migration(migrations.Migration):
    dependencies = [('crm_api', '0076_cleanup_region_sources')]
    operations = [
        migrations.RunPython(migrate_plans, migrations.RunPython.noop),
        migrations.AlterField(model_name='crmhistorylog', name='module', field=models.CharField(max_length=32, choices=[
            ('customer', '客户管理'), ('visit', '拜访管理'), ('opportunity', '商机管理'), ('sales_territory', '区域分配'),
        ])),
    ]
