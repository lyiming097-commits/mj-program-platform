from django.db import migrations, models
import django.db.models.deletion


def purge_legacy_reward_test_data(apps, schema_editor):
    RewardAttachment = apps.get_model("reward_api", "RewardAttachment")
    RewardApplication = apps.get_model("reward_api", "RewardApplication")
    RewardHistory = apps.get_model("reward_api", "RewardHistory")

    for attachment in RewardAttachment.objects.all().iterator():
        try:
            attachment.file.delete(save=False)
        except (OSError, ValueError):
            pass
    RewardHistory.objects.all().delete()
    RewardApplication.objects.all().delete()
    if schema_editor.connection.vendor == "postgresql":
        with schema_editor.connection.cursor() as cursor:
            cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")


class Migration(migrations.Migration):
    dependencies = [("reward_api", "0001_initial")]

    operations = [
        migrations.RunPython(purge_legacy_reward_test_data, migrations.RunPython.noop),
        migrations.RemoveIndex(model_name="rewardapplication", name="idx_rw_acceptor"),
        migrations.RemoveIndex(model_name="rewardapplication", name="idx_rw_reviewer"),
        migrations.RemoveIndex(model_name="rewardapplication", name="idx_rw_ruling"),
        migrations.RenameField(model_name="rewardapplication", old_name="reason_html", new_name="reward_description_html"),
        migrations.RenameField(model_name="rewardapplication", old_name="reason_text", new_name="reward_description_text"),
        migrations.RenameField(model_name="rewardapplication", old_name="review_round", new_name="approval_round"),
        migrations.RenameField(model_name="rewardprocessrecord", old_name="review_round", new_name="approval_round"),
        migrations.RemoveField(model_name="rewardapplication", name="acceptor_avatar_url"),
        migrations.RemoveField(model_name="rewardapplication", name="acceptor_name"),
        migrations.RemoveField(model_name="rewardapplication", name="acceptor_user_id"),
        migrations.RemoveField(model_name="rewardapplication", name="final_reward_type"),
        migrations.RemoveField(model_name="rewardapplication", name="final_reward_value"),
        migrations.RemoveField(model_name="rewardapplication", name="proposed_reward_type"),
        migrations.RemoveField(model_name="rewardapplication", name="proposed_reward_value"),
        migrations.RemoveField(model_name="rewardapplication", name="review_result_html"),
        migrations.RemoveField(model_name="rewardapplication", name="review_result_text"),
        migrations.RemoveField(model_name="rewardapplication", name="reviewer_avatar_url"),
        migrations.RemoveField(model_name="rewardapplication", name="reviewer_department_id"),
        migrations.RemoveField(model_name="rewardapplication", name="reviewer_department_name"),
        migrations.RemoveField(model_name="rewardapplication", name="reviewer_name"),
        migrations.RemoveField(model_name="rewardapplication", name="reviewer_user_id"),
        migrations.RemoveField(model_name="rewardapplication", name="ruling_avatar_url"),
        migrations.RemoveField(model_name="rewardapplication", name="ruling_name"),
        migrations.RemoveField(model_name="rewardapplication", name="ruling_user_id"),
        migrations.AddField(
            model_name="rewardapplication",
            name="execution_round",
            field=models.PositiveIntegerField(default=1),
        ),
        migrations.AddField(
            model_name="rewardapplication",
            name="executor_avatar_url",
            field=models.TextField(blank=True, default=""),
        ),
        migrations.AddField(
            model_name="rewardapplication",
            name="executor_department_id",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.AddField(
            model_name="rewardapplication",
            name="executor_department_name",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.AddField(
            model_name="rewardapplication",
            name="executor_name",
            field=models.CharField(default="", max_length=128),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name="rewardapplication",
            name="executor_user_id",
            field=models.CharField(default="", max_length=64),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name="rewardapplication",
            name="material_version",
            field=models.PositiveIntegerField(default=1),
        ),
        migrations.AlterField(
            model_name="rewardapplication",
            name="workflow_state",
            field=models.CharField(
                choices=[
                    ("approval", "奖励审批中"),
                    ("material_revision", "待补充材料"),
                    ("execution", "奖励执行中"),
                    ("confirmation", "奖励待确认"),
                    ("completed", "完成归档"),
                    ("rejected", "审批未通过"),
                ],
                db_index=True,
                default="approval",
                max_length=32,
            ),
        ),
        migrations.AddIndex(
            model_name="rewardapplication",
            index=models.Index(fields=["executor_user_id", "deleted_at"], name="idx_rw_executor"),
        ),
        migrations.AddField(
            model_name="rewardprocessrecord",
            name="execution_round",
            field=models.PositiveIntegerField(default=1),
        ),
        migrations.AddField(
            model_name="rewardprocessrecord",
            name="material_version",
            field=models.PositiveIntegerField(default=1),
        ),
        migrations.AlterField(
            model_name="rewardprocessrecord",
            name="action",
            field=models.CharField(
                choices=[
                    ("created", "发起审批"),
                    ("approved", "审批通过"),
                    ("approved_and_added", "审批通过并加签"),
                    ("materials_returned", "退回补充材料"),
                    ("materials_resubmitted", "重新提交材料"),
                    ("approval_rejected", "审批不通过"),
                    ("execution_approval_added", "增加补充审批"),
                    ("executor_transferred", "转交执行"),
                    ("execution_completed", "执行完成"),
                    ("implementation_confirmed", "确认奖励落实"),
                    ("execution_returned", "退回重新执行"),
                ],
                max_length=32,
            ),
        ),
        migrations.AlterField(
            model_name="rewardprocessrecord",
            name="from_state",
            field=models.CharField(
                choices=[
                    ("approval", "奖励审批中"),
                    ("material_revision", "待补充材料"),
                    ("execution", "奖励执行中"),
                    ("confirmation", "奖励待确认"),
                    ("completed", "完成归档"),
                    ("rejected", "审批未通过"),
                ],
                max_length=32,
            ),
        ),
        migrations.AlterField(
            model_name="rewardprocessrecord",
            name="to_state",
            field=models.CharField(
                choices=[
                    ("approval", "奖励审批中"),
                    ("material_revision", "待补充材料"),
                    ("execution", "奖励执行中"),
                    ("confirmation", "奖励待确认"),
                    ("completed", "完成归档"),
                    ("rejected", "审批未通过"),
                ],
                max_length=32,
            ),
        ),
        migrations.CreateModel(
            name="RewardApprovalTask",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("approver_user_id", models.CharField(max_length=64)),
                ("approver_name", models.CharField(max_length=128)),
                ("approver_avatar_url", models.TextField(blank=True, default="")),
                ("approver_department_id", models.CharField(blank=True, default="", max_length=64)),
                ("approver_department_name", models.CharField(blank=True, default="", max_length=128)),
                ("status", models.CharField(choices=[("pending", "待审批"), ("approved", "已通过"), ("returned", "已退回"), ("rejected", "未通过")], default="pending", max_length=16)),
                ("source", models.CharField(choices=[("initial", "发起时指定"), ("approver", "审批人加签"), ("executor", "执行人补审")], default="initial", max_length=16)),
                ("added_by_user_id", models.CharField(blank=True, default="", max_length=64)),
                ("added_by_name", models.CharField(blank=True, default="", max_length=128)),
                ("decision_actor_user_id", models.CharField(blank=True, default="", max_length=64)),
                ("decision_actor_name", models.CharField(blank=True, default="", max_length=128)),
                ("approved_material_version", models.PositiveIntegerField(blank=True, null=True)),
                ("approved_round", models.PositiveIntegerField(blank=True, null=True)),
                ("decided_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("application", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="approval_tasks", to="reward_api.rewardapplication")),
            ],
            options={"db_table": "reward_approval_tasks", "ordering": ["created_at", "id"]},
        ),
        migrations.CreateModel(
            name="RewardMaterialRevision",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("version", models.PositiveIntegerField()),
                ("title", models.CharField(max_length=200)),
                ("category_id_snapshot", models.BigIntegerField(blank=True, null=True)),
                ("category_name", models.CharField(blank=True, default="", max_length=80)),
                ("urgency", models.CharField(choices=[("normal", "一般"), ("urgent", "紧急")], max_length=16)),
                ("reward_description_html", models.TextField()),
                ("reward_description_text", models.TextField(blank=True, default="")),
                ("video_metadata", models.JSONField(blank=True, default=dict)),
                ("submitted_by_user_id", models.CharField(max_length=64)),
                ("submitted_by_name", models.CharField(max_length=128)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("application", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="material_revisions", to="reward_api.rewardapplication")),
            ],
            options={"db_table": "reward_material_revisions", "ordering": ["-version", "-id"]},
        ),
        migrations.AddConstraint(
            model_name="rewardapprovaltask",
            constraint=models.UniqueConstraint(fields=("application", "approver_user_id"), name="uniq_rw_approval_user"),
        ),
        migrations.AddIndex(
            model_name="rewardapprovaltask",
            index=models.Index(fields=["application", "status"], name="idx_rw_approval_state"),
        ),
        migrations.AddIndex(
            model_name="rewardapprovaltask",
            index=models.Index(fields=["approver_user_id", "status"], name="idx_rw_approver_todo"),
        ),
        migrations.AddConstraint(
            model_name="rewardmaterialrevision",
            constraint=models.UniqueConstraint(fields=("application", "version"), name="uniq_rw_material_version"),
        ),
    ]
