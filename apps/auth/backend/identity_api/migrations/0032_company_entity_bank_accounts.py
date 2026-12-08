from django.db import migrations, models


def backfill_bank_accounts(apps, schema_editor):
    Company = apps.get_model("identity_api", "PlatformCompanyEntity")
    records = Company.objects.using(schema_editor.connection.alias)
    for item in records.all().iterator():
        if item.bank_name or item.bank_account:
            records.filter(pk=item.pk).update(bank_accounts=[{
                "bankName": item.bank_name, "bankAccount": item.bank_account, "bankCode": "",
            }])


class Migration(migrations.Migration):
    dependencies = [("identity_api", "0031_country_directory")]
    operations = [
        migrations.AddField(
            model_name="platformcompanyentity", name="bank_accounts",
            field=models.JSONField(blank=True, default=list, db_default=[]),
        ),
        # Keep original fields/IDs/timestamps. Reversal would discard additional bank accounts.
        migrations.RunPython(backfill_bank_accounts),
    ]
