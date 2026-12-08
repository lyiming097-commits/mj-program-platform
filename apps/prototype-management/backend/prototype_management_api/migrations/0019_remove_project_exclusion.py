from django.db import migrations, models


def retire_project_exclusion(apps, schema_editor):
    alias = schema_editor.connection.alias
    Rule = apps.get_model('prototype_management_api', 'AppPermissionRule')
    Revision = apps.get_model('prototype_management_api', 'AppConfigurationRevision')
    Audit = apps.get_model('prototype_management_api', 'AuditLog')
    state, _ = Revision.objects.using(alias).select_for_update().get_or_create(
        key='permissions', defaults={'revision': 1})
    retired = list(Rule.objects.using(alias).filter(permission='project_excluded').values(
        'id', 'permission', 'scope_type', 'target_id', 'target_name', 'sort_order', 'created_by'))
    next_revision = state.revision + 1
    Audit.objects.using(alias).create(
        object_type='app_permissions', object_id='permissions', action='migrate',
        object_label_snapshot='移除项目访问排除',
        summary='归档并移除项目访问排除；保留管理员及关联账号管理的排除成员规则。',
        before_values={'retired_rules': retired, 'revision': state.revision},
        after_values={'permissionModel': 'application-administrator-v2', 'revision': next_revision},
        detail_version=1)
    Rule.objects.using(alias).filter(permission='project_excluded').delete()
    state.revision = next_revision
    state.save(using=alias, update_fields=['revision', 'updated_at'])


class Migration(migrations.Migration):
    dependencies = [('prototype_management_api', '0018_application_administrator')]
    operations = [
        # Retired permissions are never restored by a schema rollback.
        migrations.RunPython(retire_project_exclusion, migrations.RunPython.noop),
        migrations.AlterField(model_name='apppermissionrule', name='permission',
            field=models.CharField(max_length=16, choices=[
                ('admin', '应用管理员'), ('linked_accounts', '关联管理账号管理')])),
    ]
