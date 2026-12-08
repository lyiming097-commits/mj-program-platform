from django.db import migrations, models


def backfill_direct_contract_owners(apps, schema_editor):
    CrmContract = apps.get_model("crm_api", "CrmContract")
    Employee = apps.get_model("crm_api", "Employee")
    employee_names = dict(Employee.objects.values_list("user_id", "name"))
    for contract in CrmContract.objects.filter(opportunity__isnull=True).only(
        "contract_id",
        "created_by",
        "owner_user_id",
        "owner",
    ):
        owner_user_id = str(contract.owner_user_id or contract.created_by or "").strip()
        owner = str(contract.owner or employee_names.get(owner_user_id) or "").strip()
        if owner_user_id == contract.owner_user_id and owner == contract.owner:
            continue
        contract.owner_user_id = owner_user_id
        contract.owner = owner
        contract.save(update_fields=["owner_user_id", "owner"])


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0040_rename_contract_lifecycle_stages"),
    ]

    operations = [
        migrations.AddField(
            model_name="crmcontract",
            name="owner_user_id",
            field=models.CharField(blank=True, db_index=True, default="", max_length=64),
        ),
        migrations.AddField(
            model_name="crmcontract",
            name="owner",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
        migrations.AddField(
            model_name="crmcontract",
            name="business_user_id",
            field=models.CharField(blank=True, db_index=True, default="", max_length=64),
        ),
        migrations.AddField(
            model_name="crmcontract",
            name="business_user_name",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
        migrations.RunPython(backfill_direct_contract_owners, migrations.RunPython.noop),
    ]
