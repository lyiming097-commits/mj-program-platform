from django.db import migrations, models
from django.db.models import F


def retire_tiers(apps, schema_editor):
    alias = schema_editor.connection.alias
    Rule = apps.get_model('prototype_management_api', 'AppPermissionRule')
    Revision = apps.get_model('prototype_management_api', 'AppConfigurationRevision')
    Audit = apps.get_model('prototype_management_api', 'AuditLog')
    retired = list(Rule.objects.using(alias).filter(permission__in=['view', 'edit']).values(
        'permission', 'scope_type', 'target_id', 'target_name', 'sort_order', 'created_by'))
    if not retired:
        return
    for row in retired:
        if row['permission'] == 'view' and row['scope_type'] == 'excludedEmployee':
            Rule.objects.using(alias).get_or_create(permission='project_excluded', scope_type='employee',
                target_id=row['target_id'], defaults={key: row[key] for key in ['target_name', 'sort_order', 'created_by']})
    Rule.objects.using(alias).filter(permission__in=['view', 'edit']).delete()
    state, _ = Revision.objects.using(alias).get_or_create(key='permissions', defaults={'revision': 1})
    Revision.objects.using(alias).filter(pk=state.pk).update(revision=F('revision') + 1)
    Audit.objects.using(alias).create(object_type='app_permissions', object_id='permissions',
        object_label_snapshot='应用管理员权限调整', action='migrate',
        summary='撤销查看及编辑应用授权；保留项目访问排除，不升级管理员。',
        before_values={'retired_rules': retired}, after_values={'application_role': 'admin'}, detail_version=1)


class Migration(migrations.Migration):
    dependencies = [('prototype_management_api', '0017_remove_structure_requirements')]
    operations = [
        migrations.RunPython(retire_tiers),
        migrations.AlterField(model_name='apppermissionrule', name='permission',
            field=models.CharField(max_length=16, choices=[('admin', '应用管理员'),
                ('project_excluded', '项目访问排除'), ('linked_accounts', '关联管理账号管理')])),
    ]
