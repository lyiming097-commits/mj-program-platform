from django.db import migrations, models


PERIOD_CHOICES = (
    ("early", "前期"),
    ("early_middle", "前中期"),
    ("middle", "中期"),
    ("middle_late", "中后期"),
    ("late", "末期"),
)


def period_for_sequence(sequence_no):
    return {
        1: "early",
        2: "early_middle",
        3: "middle",
        4: "middle_late",
    }.get(sequence_no, "late")


def populate_lifecycle_periods(apps, schema_editor):
    TemplateStage = apps.get_model("dev_management_api", "ProjectTemplateStage")
    ProjectStage = apps.get_model("dev_management_api", "ProjectStage")

    template_periods = {}
    template_stages = list(TemplateStage.objects.all().only("id", "sequence_no"))
    for stage in template_stages:
        stage.lifecycle_period = period_for_sequence(stage.sequence_no)
        template_periods[stage.pk] = stage.lifecycle_period
    if template_stages:
        TemplateStage.objects.bulk_update(template_stages, ["lifecycle_period"])

    project_stages = list(
        ProjectStage.objects.all().only("id", "template_stage_id", "sequence_no")
    )
    for stage in project_stages:
        stage.lifecycle_period = template_periods.get(
            stage.template_stage_id,
            period_for_sequence(stage.sequence_no),
        )
    if project_stages:
        ProjectStage.objects.bulk_update(project_stages, ["lifecycle_period"])


class Migration(migrations.Migration):
    dependencies = [
        ("dev_management_api", "0050_requirement_origins"),
    ]

    operations = [
        migrations.AddField(
            model_name="projecttemplatestage",
            name="lifecycle_period",
            field=models.CharField(
                choices=PERIOD_CHOICES,
                default="early",
                max_length=24,
            ),
        ),
        migrations.AddField(
            model_name="projectstage",
            name="lifecycle_period",
            field=models.CharField(
                choices=PERIOD_CHOICES,
                default="early",
                max_length=24,
            ),
        ),
        migrations.RunPython(populate_lifecycle_periods, migrations.RunPython.noop),
    ]
