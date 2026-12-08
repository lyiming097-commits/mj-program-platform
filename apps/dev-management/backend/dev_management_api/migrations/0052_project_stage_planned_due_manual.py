from django.db import migrations, models


def mark_existing_dates_manual(apps, schema_editor):
    Stage = apps.get_model("dev_management_api", "ProjectStage")
    Stage.objects.filter(planned_due_date__isnull=False).update(planned_due_manual=True)


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0051_project_lifecycle_periods")]

    operations = [
        migrations.AddField(
            model_name="projectstage",
            name="planned_due_manual",
            field=models.BooleanField(default=False),
        ),
        migrations.RunPython(mark_existing_dates_manual, migrations.RunPython.noop),
    ]
