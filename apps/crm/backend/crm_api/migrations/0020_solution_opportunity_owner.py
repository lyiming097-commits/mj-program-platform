from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0019_procurement_sync_settings"),
    ]

    operations = [
        migrations.AlterField(
            model_name="crmpermissionrule",
            name="permission",
            field=models.CharField(
                choices=[
                    ("admin", "CRM管理员"),
                    ("user", "CRM销售管理"),
                    ("attendance", "考勤管理设置"),
                    ("opportunity", "商机客户跟踪管理设置"),
                    ("solution", "方案人员"),
                ],
                max_length=16,
            ),
        ),
        migrations.AddField(
            model_name="crmopportunity",
            name="solution_owner_name",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.AddField(
            model_name="crmopportunity",
            name="solution_owner_user_id",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.AddIndex(
            model_name="crmopportunity",
            index=models.Index(fields=["solution_owner_user_id"], name="idx_crm_opp_solution_uid"),
        ),
    ]
