import django.db.models.deletion
from django.db import migrations, models

import task_management_api.models


class Migration(migrations.Migration):

    dependencies = [
        ("task_management_api", "0013_taskitem_assignee_and_due_date"),
    ]

    operations = [
        migrations.AddField(
            model_name="taskitem",
            name="detail_html",
            field=models.TextField(blank=True, default=""),
        ),
        migrations.AddField(
            model_name="taskitem",
            name="detail_text",
            field=models.TextField(blank=True, default=""),
        ),
        migrations.CreateModel(
            name="TaskAttachment",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "file",
                    models.FileField(
                        max_length=500,
                        upload_to=task_management_api.models.task_attachment_upload_to,
                    ),
                ),
                ("original_name", models.CharField(max_length=255)),
                ("mime_type", models.CharField(max_length=127)),
                ("size", models.PositiveBigIntegerField()),
                ("uploaded_by_user_id", models.CharField(max_length=64)),
                (
                    "uploaded_by_name",
                    models.CharField(blank=True, default="", max_length=255),
                ),
                (
                    "uploaded_actor_user_id",
                    models.CharField(blank=True, default="", max_length=64),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "task",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="attachments",
                        to="task_management_api.taskitem",
                    ),
                ),
            ],
            options={
                "db_table": "task_attachments",
                "ordering": ["created_at", "id"],
                "indexes": [
                    models.Index(
                        fields=["task", "created_at"],
                        name="idx_task_attach_task_time",
                    ),
                    models.Index(
                        fields=["uploaded_by_user_id"],
                        name="idx_task_attach_uploader",
                    ),
                ],
            },
        ),
    ]
