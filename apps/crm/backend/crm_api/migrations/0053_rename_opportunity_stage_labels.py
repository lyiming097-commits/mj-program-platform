from django.db import migrations


STAGE_RENAMES = (
    ("中标确认", "中标待签"),
    ("项目待审", "待审合同"),
    ("项目签订", "已签合同"),
)


def rename_opportunity_stages(apps, schema_editor):
    opportunity_model = apps.get_model("crm_api", "CrmOpportunity")
    snapshot_model = apps.get_model("crm_api", "CrmOpportunityDailySnapshot")
    for old_stage, new_stage in STAGE_RENAMES:
        opportunity_model.objects.filter(stage=old_stage).update(stage=new_stage)
        snapshot_model.objects.filter(stage=old_stage).update(stage=new_stage)


def restore_opportunity_stages(apps, schema_editor):
    opportunity_model = apps.get_model("crm_api", "CrmOpportunity")
    snapshot_model = apps.get_model("crm_api", "CrmOpportunityDailySnapshot")
    for old_stage, new_stage in reversed(STAGE_RENAMES):
        opportunity_model.objects.filter(stage=new_stage).update(stage=old_stage)
        snapshot_model.objects.filter(stage=new_stage).update(stage=old_stage)


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0052_crmsalesdeparturehandoverplan_handover_counts"),
    ]

    operations = [
        migrations.RunPython(rename_opportunity_stages, restore_opportunity_stages),
    ]
