from django.db import migrations, models
from django.utils import timezone

import dev_management_api.requirements.development_periods


def backfill_requirement_development_year(apps, schema_editor):
    Requirement = apps.get_model("dev_management_api", "DevelopmentRequirement")
    fallback_date = timezone.localdate()
    requirements = Requirement._base_manager.all().only(
        "id",
        "created_date",
        "created_at",
        "development_month",
        "development_year",
    )
    for requirement in requirements.iterator():
        base_date = requirement.created_date
        if base_date is None and requirement.created_at is not None:
            created_at = requirement.created_at
            if timezone.is_aware(created_at):
                created_at = timezone.localtime(created_at)
            base_date = created_at.date()
        base_date = base_date or fallback_date
        try:
            month = int(str(requirement.development_month).removesuffix("月"))
        except (TypeError, ValueError):
            month = base_date.month
        inferred_year = base_date.year + (1 if month < base_date.month else 0)
        requirement.development_year = min(9999, max(2000, inferred_year))
        requirement.save(update_fields=["development_year"])


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0045_project_stage_tags")]

    operations = [
        migrations.AddField(
            model_name="developmentrequirement",
            name="development_year",
            field=models.PositiveSmallIntegerField(null=True),
        ),
        migrations.RunPython(
            backfill_requirement_development_year,
            migrations.RunPython.noop,
        ),
        migrations.AlterField(
            model_name="developmentrequirement",
            name="development_year",
            field=models.PositiveSmallIntegerField(
                default=dev_management_api.requirements.development_periods.current_development_year,
            ),
        ),
        migrations.AddConstraint(
            model_name="developmentrequirement",
            constraint=models.CheckConstraint(
                condition=models.Q(development_year__gte=2000, development_year__lte=9999),
                name="chk_dev_req_year",
            ),
        ),
    ]
