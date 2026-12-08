import uuid

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("crm_api", "0096_unified_sales_activities")]

    operations = [
        migrations.CreateModel(
            name="CrmWorkLogComment",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("author_user_id", models.CharField(max_length=64)),
                ("author_name", models.CharField(blank=True, default="", max_length=255)),
                ("actor_user_id", models.CharField(blank=True, default="", max_length=64)),
                ("content", models.TextField()),
                ("audiences", models.JSONField(default=list)),
                ("request_id", models.UUIDField()),
                ("request_hash", models.CharField(max_length=64)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("work_log", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,
                    related_name="comments", to="crm_api.crmworklog")),
            ],
            options={
                "db_table": "crm_work_log_comments",
                "ordering": ["-created_at", "-id"],
                "constraints": [models.UniqueConstraint(fields=("work_log", "author_user_id", "request_id"),
                    name="uniq_worklog_comment_request")],
            },
        ),
        migrations.CreateModel(
            name="CrmWorkLogCommentRecipient",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("user_id", models.CharField(max_length=64)),
                ("name", models.CharField(blank=True, default="", max_length=255)),
                ("comment", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                    related_name="recipients", to="crm_api.crmworklogcomment")),
            ],
            options={
                "db_table": "crm_work_log_comment_recipients",
                "indexes": [models.Index(fields=["user_id", "comment"], name="idx_worklog_comment_recipient")],
                "constraints": [models.UniqueConstraint(fields=("comment", "user_id"),
                    name="uniq_worklog_comment_recipient")],
            },
        ),
    ]
