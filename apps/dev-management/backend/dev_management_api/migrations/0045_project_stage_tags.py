from django.db import migrations, models
import django.db.models.deletion
import django.db.models.functions.text


def seed_project_stage_tags(apps, schema_editor):
    ProjectStageTag = apps.get_model("dev_management_api", "ProjectStageTag")
    ProjectTemplateStage = apps.get_model("dev_management_api", "ProjectTemplateStage")
    ProjectStage = apps.get_model("dev_management_api", "ProjectStage")

    tags_by_name = {}
    seed_stages = ProjectTemplateStage.objects.filter(
        template__is_active=True,
    ).order_by("template_id", "sequence_no", "id")
    for stage in seed_stages.iterator():
        name = str(stage.name or "").strip()
        key = name.casefold()
        if not key or key in tags_by_name:
            continue
        tags_by_name[key] = ProjectStageTag.objects.create(name=name)

    if not tags_by_name:
        return

    for stage in ProjectTemplateStage.objects.all().iterator():
        tag = tags_by_name.get(str(stage.name or "").strip().casefold())
        if tag is not None:
            ProjectTemplateStage.objects.filter(pk=stage.pk).update(tag_id=tag.pk)

    for stage in ProjectStage.objects.all().iterator():
        tag = tags_by_name.get(str(stage.name or "").strip().casefold())
        if tag is not None:
            ProjectStage.objects.filter(pk=stage.pk).update(tag_id=tag.pk)


class Migration(migrations.Migration):
    dependencies = [
        ("dev_management_api", "0044_normalize_requirement_types"),
    ]

    operations = [
        migrations.CreateModel(
            name="ProjectStageTag",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=128)),
                ("is_active", models.BooleanField(default=True)),
                ("created_by_user_id", models.CharField(blank=True, default="", max_length=64)),
                ("updated_by_user_id", models.CharField(blank=True, default="", max_length=64)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "db_table": "dev_project_stage_tags",
                "ordering": ["name", "id"],
            },
        ),
        migrations.AddField(
            model_name="projecttemplatestage",
            name="tag",
            field=models.ForeignKey(
                blank=True,
                db_column="tag_id",
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="template_stages",
                to="dev_management_api.projectstagetag",
            ),
        ),
        migrations.AddField(
            model_name="projectstage",
            name="tag",
            field=models.ForeignKey(
                blank=True,
                db_column="tag_id",
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="project_stages",
                to="dev_management_api.projectstagetag",
            ),
        ),
        migrations.RunPython(seed_project_stage_tags, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name="projectstagetag",
            constraint=models.UniqueConstraint(
                django.db.models.functions.text.Lower("name"),
                name="uniq_dev_project_stage_tag_name_ci",
            ),
        ),
        migrations.AddIndex(
            model_name="projectstagetag",
            index=models.Index(fields=["is_active", "name"], name="idx_dev_stage_tag_active"),
        ),
    ]
