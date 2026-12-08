from django.db import migrations


FORWARD_STAGE_MAP = {
    "销售发起": "待签订",
    "商务审核": "执行中",
    "合同归档": "已归档",
}
REVERSE_STAGE_MAP = {value: key for key, value in FORWARD_STAGE_MAP.items()}


def rename_contract_stages(apps, schema_editor):
    CrmContract = apps.get_model("crm_api", "CrmContract")
    for old_stage, new_stage in FORWARD_STAGE_MAP.items():
        CrmContract.objects.filter(contract_stage=old_stage).update(contract_stage=new_stage)
    CrmContract.objects.filter(contract_stage="").update(contract_stage="待签订")


def restore_contract_stages(apps, schema_editor):
    CrmContract = apps.get_model("crm_api", "CrmContract")
    for new_stage, old_stage in REVERSE_STAGE_MAP.items():
        CrmContract.objects.filter(contract_stage=new_stage).update(contract_stage=old_stage)


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0039_shipment_attachments_and_fields"),
    ]

    operations = [
        migrations.RunPython(rename_contract_stages, restore_contract_stages),
    ]
