from django.db import migrations, models
import django.db.models.deletion


def backfill_project_owners(apps, schema_editor):
    DevelopmentProject = apps.get_model("dev_management_api", "DevelopmentProject")
    ProjectParticipant = apps.get_model("dev_management_api", "ProjectParticipant")

    participants = [
        ProjectParticipant(
            project_id=project.pk,
            user_id=project.owner_user_id,
            user_name_snapshot=project.owner_name_snapshot,
            added_by_user_id=project.created_by_user_id,
        )
        for project in DevelopmentProject.objects.exclude(owner_user_id="").iterator(chunk_size=500)
    ]
    ProjectParticipant.objects.bulk_create(participants, ignore_conflicts=True)


class Migration(migrations.Migration):

    dependencies = [
        ("dev_management_api", "0016_project_product_scope"),
    ]

    operations = [
        migrations.CreateModel(
            name="ProjectParticipant",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("user_id", models.CharField(max_length=64)),
                ("user_name_snapshot", models.CharField(blank=True, default="", max_length=128)),
                ("added_by_user_id", models.CharField(blank=True, default="", max_length=64)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("project", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="participants", to="dev_management_api.developmentproject")),
            ],
            options={
                "db_table": "dev_project_participants",
                "ordering": ["created_at", "id"],
            },
        ),
        migrations.AddConstraint(
            model_name="projectparticipant",
            constraint=models.UniqueConstraint(fields=("project", "user_id"), name="uniq_dev_project_participant"),
        ),
        migrations.AddIndex(
            model_name="projectparticipant",
            index=models.Index(fields=["user_id", "project"], name="idx_dev_participant_user"),
        ),
        migrations.RunPython(backfill_project_owners, migrations.RunPython.noop),
    ]
