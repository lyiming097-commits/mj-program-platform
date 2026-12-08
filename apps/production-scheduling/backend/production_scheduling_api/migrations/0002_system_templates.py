from django.db import migrations


def initialize(apps, schema_editor):
    Resource = apps.get_model('production_scheduling_api', 'APSResource')
    Mutex = apps.get_model('production_scheduling_api', 'APSMutex')
    Mutex.objects.using(schema_editor.connection.alias).get_or_create(key='shared')
    for code, name in [('sheet', '钣金车间'), ('wood', '木工车间'), ('assembly', '装配车间')]:
        Resource.objects.using(schema_editor.connection.alias).get_or_create(code=code, defaults={
            'name': name, 'staff': 0, 'daily_hours': 0, 'weekdays': [],
            'confirmed': False, 'created_by_user_id': 'system-initialization'})


class Migration(migrations.Migration):
    dependencies = [('production_scheduling_api', '0001_initial')]
    operations = [migrations.RunPython(initialize, migrations.RunPython.noop)]
