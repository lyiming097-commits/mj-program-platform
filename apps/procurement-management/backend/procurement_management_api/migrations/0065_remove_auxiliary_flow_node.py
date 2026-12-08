"""Retire the auxiliary-only node without losing its discussions or reminders."""
from django.db import migrations


def retire_node(apps, schema_editor):
    database = schema_editor.connection.alias
    records = apps.get_model('procurement_management_api', 'TaskNodeRecord').objects.using(database)
    records.filter(node_id='direct_purchase').update(node_id='quality')
    reminders = apps.get_model('procurement_management_api', 'ReminderTask').objects.using(database)
    reminders.filter(task__isnull=False, node_key='direct_purchase').update(node_key='quality')
    operations = apps.get_model('procurement_management_api', 'TaskNodeOperation').objects.using(database)
    for row in operations.filter(node_id='direct_purchase').iterator():
        if operations.filter(ledger_id=row.ledger_id, task_id=row.task_id, node_id='quality',
                             operation_key=row.operation_key).exists():
            row.operation_key = f'legacy-{row.pk}'
        row.node_id = 'quality'
        row.save(using=database, update_fields=['node_id', 'operation_key'])
    plans = apps.get_model('procurement_management_api', 'ProcurementNodePlan').objects.using(database)
    plans.filter(object_type='procurementtask', node_key='direct_purchase').delete()
    for plan in plans.filter(object_type='procurementtask').iterator():
        snapshot = plan.rules_snapshot or {}
        if 'direct_purchase' in snapshot.get('deliveryNodeDays', {}):
            snapshot['deliveryNodeDays'].pop('direct_purchase')
            plan.rules_snapshot = snapshot
            plan.save(using=database, update_fields=['rules_snapshot'])


class Migration(migrations.Migration):
    dependencies = [('procurement_management_api', '0064_manual_production_completion')]
    operations = [migrations.RunPython(retire_node, migrations.RunPython.noop)]
