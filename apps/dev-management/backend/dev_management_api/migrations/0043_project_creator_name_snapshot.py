from django.db import migrations, models


def backfill_project_creator_names(apps, schema_editor):
    Project = apps.get_model("dev_management_api", "DevelopmentProject")
    AuditLog = apps.get_model("dev_management_api", "AuditLog")
    database = schema_editor.connection.alias

    creator_names = {}
    logs = (
        AuditLog.objects.using(database)
        .filter(object_type="project", action="create")
        .exclude(actor_name_snapshot="")
        .order_by("created_at", "id")
        .values_list(
            "object_id",
            "subject_user_id",
            "actor_user_id",
            "actor_name_snapshot",
        )
    )
    for object_id, subject_user_id, actor_user_id, actor_name in logs.iterator():
        if not subject_user_id or subject_user_id != actor_user_id:
            continue
        creator_names.setdefault(
            str(object_id),
            (str(subject_user_id), str(actor_name).strip()[:128]),
        )

    updates = []
    projects = (
        Project.objects.using(database)
        .filter(created_by_name_snapshot="")
        .only("id", "created_by_user_id", "created_by_name_snapshot")
    )
    for project in projects.iterator():
        creator = creator_names.get(str(project.pk))
        if creator is None or creator[0] != project.created_by_user_id:
            continue
        project.created_by_name_snapshot = creator[1]
        updates.append(project)
    if updates:
        Project.objects.using(database).bulk_update(
            updates,
            ["created_by_name_snapshot"],
            batch_size=500,
        )


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0042_product_comment_multiple_acceptances")]

    operations = [
        migrations.AddField(
            model_name="developmentproject",
            name="created_by_name_snapshot",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.RunPython(
            backfill_project_creator_names,
            migrations.RunPython.noop,
        ),
    ]
