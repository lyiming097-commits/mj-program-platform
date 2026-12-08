from django.db import migrations


OLD_PENDING_STAGE = "合同待审"
OLD_SIGNED_STAGE = "合同签订"
NEW_PENDING_STAGE = "项目待审"
NEW_SIGNED_STAGE = "项目签订"


def rename_snapshot_stages(apps, schema_editor):
    snapshot_model = apps.get_model("crm_api", "CrmOpportunityDailySnapshot")
    snapshot_model.objects.filter(stage=OLD_PENDING_STAGE).update(stage=NEW_PENDING_STAGE)
    snapshot_model.objects.filter(stage=OLD_SIGNED_STAGE).update(stage=NEW_SIGNED_STAGE)


def restore_snapshot_stages(apps, schema_editor):
    snapshot_model = apps.get_model("crm_api", "CrmOpportunityDailySnapshot")
    snapshot_model.objects.filter(stage=NEW_PENDING_STAGE).update(stage=OLD_PENDING_STAGE)
    snapshot_model.objects.filter(stage=NEW_SIGNED_STAGE).update(stage=OLD_SIGNED_STAGE)


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0022_rename_opportunity_contract_stages"),
    ]

    operations = [
        migrations.RunPython(rename_snapshot_stages, restore_snapshot_stages),
    ]
