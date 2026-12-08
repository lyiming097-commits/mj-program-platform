from django.db import migrations, models


def backfill_crm_status(apps, _schema_editor):
    Opportunity = apps.get_model("maijie_mall_api", "Opportunity")
    Opportunity.objects.filter(stage__in=["失败/放弃", "lost"]).update(crm_status="失败/放弃")


class Migration(migrations.Migration):

    dependencies = [
        ("maijie_mall_api", "0013_crm_opportunity_projection"),
    ]

    operations = [
        migrations.AddField(
            model_name="opportunity",
            name="crm_status",
            field=models.CharField(
                choices=[("进行中", "进行中"), ("失败/放弃", "失败/放弃")],
                db_index=True,
                default="进行中",
                max_length=32,
            ),
        ),
        migrations.RunPython(backfill_crm_status, migrations.RunPython.noop),
    ]
