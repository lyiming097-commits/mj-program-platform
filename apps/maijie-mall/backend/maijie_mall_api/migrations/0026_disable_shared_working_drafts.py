from django.db import migrations


def disable_shared_working_drafts(apps, _schema_editor):
    WorkingDraft = apps.get_model('maijie_mall_api', 'SolutionWorkingDraft')
    WorkingDraft.objects.filter(is_shared=True).update(is_shared=False)


class Migration(migrations.Migration):

    dependencies = [
        ('maijie_mall_api', '0025_solutionworkingdraft_is_shared_and_more'),
    ]

    operations = [
        migrations.RunPython(disable_shared_working_drafts, migrations.RunPython.noop),
    ]
