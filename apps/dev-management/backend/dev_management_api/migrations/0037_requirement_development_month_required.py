from django.db import migrations, models
from django.utils import timezone


VALID_MONTHS = tuple(f"{month}\u6708" for month in range(1, 13))


def backfill_requirement_development_month(apps, schema_editor):
    Requirement = apps.get_model("dev_management_api", "DevelopmentRequirement")
    database = schema_editor.connection.alias
    fallback_month = f"{timezone.localdate().month}\u6708"
    updates = []

    requirements = Requirement.objects.using(database).exclude(
        development_month__in=VALID_MONTHS,
    ).only("id", "created_date", "created_at", "development_month")
    for requirement in requirements.iterator():
        source_date = requirement.created_date or requirement.created_at
        requirement.development_month = (
            f"{source_date.month}\u6708" if source_date is not None else fallback_month
        )
        updates.append(requirement)
    if updates:
        Requirement.objects.using(database).bulk_update(
            updates,
            ["development_month"],
            batch_size=500,
        )


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0036_requirement_creator_name_snapshot")]

    operations = [
        migrations.RunPython(
            backfill_requirement_development_month,
            migrations.RunPython.noop,
        ),
        migrations.AlterField(
            model_name="developmentrequirement",
            name="development_month",
            field=models.CharField(
                choices=[(month, month) for month in VALID_MONTHS],
                max_length=16,
            ),
        ),
        migrations.AddConstraint(
            model_name="developmentrequirement",
            constraint=models.CheckConstraint(
                condition=models.Q(development_month__in=VALID_MONTHS),
                name="chk_dev_req_month",
            ),
        ),
    ]
