"""Retain compatibility FKs, retire configurable ledger partitions safely."""
from django.db import migrations


def unify(apps, schema_editor):
    label = 'production_scheduling_api'
    alias = schema_editor.connection.alias
    Ledger = apps.get_model(label, 'Ledger')
    ledgers = list(Ledger.objects.using(alias).order_by('created_at', 'id'))
    occupied = set()
    for model in apps.get_app_config(label).get_models():
        if any(field.name == 'ledger' and field.is_relation for field in model._meta.fields):
            occupied.update(model.objects.using(alias).values_list('ledger_id', flat=True).distinct())
    if len(occupied) > 1:
        raise RuntimeError('生产排程存在多套业务记录，请先审核并迁移到同一工作区；本迁移不会自动合并或删除记录。')
    root = next((row for row in ledgers if row.pk in occupied), None)
    root = root or next((row for row in ledgers if row.code == '__production_workspace__'), None)
    root = root or (ledgers[0] if ledgers else None)
    if root and any(row.code == '__production_workspace__' and row.pk != root.pk for row in ledgers):
        raise RuntimeError('统一工作区与已有业务归属不同，请先审核迁移；不会自动覆盖已有工作区。')
    if root:
        # Preserve previous display/configuration values for a reviewed rollback.
        snapshot = dict(root.subject_snapshot or {})
        snapshot['beforeUnifiedWorkspace'] = {key: getattr(root, key) for key in ('code', 'name', 'enabled')}
        root.subject_snapshot = snapshot
        root.code, root.name, root.enabled = '__production_workspace__', '生产排程', True
        root.save(using=alias)
    else:
        root = Ledger.objects.using(alias).create(code='__production_workspace__', name='生产排程',
            subject_id='', created_by_user_id='system')
    Ledger.objects.using(alias).exclude(pk=root.pk).update(enabled=False)
    Preferences = apps.get_model(label, 'UserPreferences')
    for row in Preferences.objects.using(alias).iterator():
        value = dict(row.value or {})
        if 'defaultLedgerId' in value:
            value.pop('defaultLedgerId')
            row.value = value
            row.revision += 1
            row.save(using=alias, update_fields=['value', 'revision'])
    # Historical plans retain their immutable payload; all new queries/actions
    # use the unified scope, irrespective of their compatibility ledger_ids.


class Migration(migrations.Migration):
    dependencies = [('production_scheduling_api', '0003_remove_workshop_workshop_capacity_valid_and_more')]
    operations = [migrations.RunPython(unify, migrations.RunPython.noop)]
