from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("task_management_api", "0079_reminder_checkpoints_archive_assets")]

    operations = [migrations.CreateModel(
        name="TaskDailyCollaborationEntry",
        fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("owner_user_id", models.CharField(max_length=64)),
            ("business_date", models.DateField()),
            ("relationship", models.CharField(choices=[("incoming", "他人交办我的"), ("outgoing", "我交办他人的")], max_length=16)),
            ("created_at", models.DateTimeField(auto_now_add=True)),
            ("task", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                related_name="daily_collaboration_entries", to="task_management_api.taskitem")),
        ],
        options={"db_table": "task_daily_collaboration_entries", "constraints": [
            models.UniqueConstraint(fields=("owner_user_id", "business_date", "task", "relationship"),
                name="uniq_daily_collaboration_entry")
        ]},
    )]
