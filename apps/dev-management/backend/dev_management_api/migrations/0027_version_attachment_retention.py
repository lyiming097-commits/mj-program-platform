from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0026_product_scoped_version_trees")]

    operations = [
        migrations.CreateModel(
            name="AppGeneralConfiguration",
            fields=[
                (
                    "id",
                    models.PositiveSmallIntegerField(
                        default=1,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                ("version_attachment_retention_enabled", models.BooleanField(default=False)),
                ("retained_version_count", models.PositiveIntegerField(default=50)),
                ("version_attachment_soft_delete_days", models.PositiveIntegerField(default=30)),
                ("revision", models.PositiveBigIntegerField(default=1)),
                ("updated_by_user_id", models.CharField(blank=True, default="", max_length=64)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "db_table": "app_general_configuration",
                "constraints": [
                    models.CheckConstraint(condition=models.Q(("id", 1)), name="chk_dev_general_singleton"),
                    models.CheckConstraint(
                        condition=models.Q(("retained_version_count__gte", 1), ("retained_version_count__lte", 10000)),
                        name="chk_dev_retained_versions",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            ("version_attachment_soft_delete_days__gte", 1),
                            ("version_attachment_soft_delete_days__lte", 3650),
                        ),
                        name="chk_dev_attach_grace_days",
                    ),
                ],
            },
        ),
        migrations.AddField(
            model_name="versionattachment",
            name="retention_deleted_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="versionattachment",
            name="retention_purge_requested_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddIndex(
            model_name="versionattachment",
            index=models.Index(
                fields=["retention_deleted_at", "retention_purge_requested_at"],
                name="idx_dev_ver_attach_purge",
            ),
        ),
    ]
