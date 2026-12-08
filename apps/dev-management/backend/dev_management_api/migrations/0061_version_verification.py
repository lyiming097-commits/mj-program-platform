from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0060_version_branch_default_main_kind")]

    operations = [
        migrations.AddField(
            model_name="versionlog", name="verification_revision",
            field=models.PositiveIntegerField(default=0, editable=False),
        ),
        migrations.CreateModel(
            name="VersionVerification",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("kind", models.CharField(choices=[("procurement", "采购核验"), ("production", "生产核验"), ("test", "测试核验")], max_length=16)),
                ("verified_by_user_id", models.CharField(blank=True, default="", max_length=64)),
                ("verified_by_name_snapshot", models.CharField(blank=True, default="", max_length=128)),
                ("verified_at", models.DateTimeField(blank=True, null=True)),
                ("version", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="verifications", to="dev_management_api.versionlog")),
            ],
            options={
                "db_table": "dev_version_verifications",
                "constraints": [
                    models.UniqueConstraint(fields=("version", "kind"), name="uniq_dev_version_verification"),
                    models.CheckConstraint(condition=models.Q(kind__in=("procurement", "production", "test")), name="chk_dev_version_verification_kind"),
                ],
            },
        ),
    ]
