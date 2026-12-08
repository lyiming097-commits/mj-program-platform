from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('dev_management_api', '0091_task_provider')]

    operations = [
        migrations.AddField(
            model_name='projectcomment',
            name='acknowledged_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
