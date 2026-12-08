from datetime import timedelta

from django.db import migrations, models
from django.utils import timezone


def preserve_plan_dates(apps, schema_editor):
    Task = apps.get_model('procurement_management_api', 'WorkshopTask')
    Schedule = apps.get_model('procurement_management_api', 'WorkshopSchedule')
    database = schema_editor.connection.alias
    for task in Task.objects.using(database).select_related('workshop').iterator():
        old = task.plan_details or {}
        rows = list(Schedule.objects.using(database).filter(task_id=task.pk, status='locked'))
        if not rows:
            rows = list(Schedule.objects.using(database).filter(task_id=task.pk, status='draft'))
        start, end = old.get('plannedStart'), old.get('plannedEnd')
        if rows:
            start = start or timezone.localdate(min(row.starts_at for row in rows)).isoformat()
            if not end:
                finish = max(row.ends_at for row in rows)
                days = old.get('otherProcessDays', task.workshop.continuation_days) if task.workshop.code != 'assembly' else 0
                finish += timedelta(days=float(days or 0))
                end = timezone.localdate(finish).isoformat()
        Task.objects.using(database).filter(pk=task.pk).update(plan_details={
            'plannedStart': start, 'plannedEnd': end,
            'manualStart': bool(old.get('manualStart')), 'manualEnd': bool(old.get('manualEnd')),
        })


def remove_unused_devices(apps, schema_editor):
    Resource = apps.get_model('procurement_management_api', 'WorkshopResource')
    Sheet = apps.get_model('procurement_management_api', 'AssemblySheet')
    database = schema_editor.connection.alias
    used = Sheet.objects.using(database).values('group_id')
    unused = Resource.objects.using(database).exclude(workshop__code='assembly').exclude(pk__in=used)
    # Django's historical reverse-relation cache can still contain the two
    # removed tables. The only surviving reference is protected explicitly
    # above, so delete these IDs without collecting obsolete related models.
    ids = list(unused.values_list('pk', flat=True))
    Resource.objects.using(database).filter(pk__in=ids)._raw_delete(database)
    if schema_editor.connection.vendor == 'postgresql':
        # Finish deferred FK events before changing this table's columns.
        schema_editor.execute('SET CONSTRAINTS ALL IMMEDIATE')
        schema_editor.execute('SET CONSTRAINTS ALL DEFERRED')


def restore_reservation_integrity(apps, schema_editor):
    """Reverse schema changes must also restore historical PostgreSQL FKs."""
    if schema_editor.connection.vendor != 'postgresql':
        return
    for name in ('ResourceFault', 'WorkshopSchedule'):
        model = apps.get_model('procurement_management_api', name)
        for field in model._meta.fields:
            parent = field.related_model if field.is_relation else None
            if field.name == 'operation_step' or not parent or not any(x.name == 'ledger' for x in parent._meta.fields):
                continue
            constraint = f'pm_ws_{model._meta.model_name}_{field.name}'
            schema_editor.execute(f'ALTER TABLE {model._meta.db_table} ADD CONSTRAINT {constraint} FOREIGN KEY (ledger_id, {field.column}) REFERENCES {parent._meta.db_table} (ledger_id, id) DEFERRABLE INITIALLY DEFERRED')
    schema_editor.execute('ALTER TABLE workshop_schedules ADD CONSTRAINT pm_schedule_step_ledger FOREIGN KEY (ledger_id, operation_step_id) REFERENCES workshop_execution_steps (ledger_id, id) DEFERRABLE INITIALLY DEFERRED')
    schema_editor.execute('ALTER TABLE workshop_schedules ADD CONSTRAINT pm_schedule_step_task FOREIGN KEY (task_id, operation_step_id) REFERENCES workshop_execution_steps (task_id, id) DEFERRABLE INITIALLY DEFERRED')


class Migration(migrations.Migration):
    dependencies = [('procurement_management_api', '0055_process_step_integrity')]

    operations = [
        migrations.RunPython(preserve_plan_dates, migrations.RunPython.noop),
        migrations.RunPython(migrations.RunPython.noop, restore_reservation_integrity),
        migrations.DeleteModel(name='ResourceFault'),
        migrations.DeleteModel(name='WorkshopSchedule'),
        migrations.RunPython(remove_unused_devices, migrations.RunPython.noop),
        migrations.RemoveField(model_name='workshopresource', name='kind'),
        migrations.RemoveConstraint(model_name='workshopresource', name='resource_capacity_positive'),
        migrations.RemoveField(model_name='workshopresource', name='hourly_capacity'),
        migrations.RemoveField(model_name='workshopresource', name='supported_processes'),
        migrations.AddConstraint(
            model_name='workshopresource',
            constraint=models.CheckConstraint(condition=models.Q(staff__gt=0), name='resource_capacity_positive'),
        ),
    ]
