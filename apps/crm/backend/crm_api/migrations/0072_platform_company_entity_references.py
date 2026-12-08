from django.db import migrations, models


def retain_business_snapshots(apps, schema_editor):
    alias = schema_editor.connection.alias
    for name in ("CrmInvoiceApplication", "CrmPaymentRecord", "CrmExpenseRecord"):
        model = apps.get_model("crm_api", name)
        for record in model.objects.using(alias).select_related("company_entity").iterator(chunk_size=500):
            entity = record.company_entity
            if entity is None:
                continue
            fields = []
            if not record.company_name:
                record.company_name = entity.company_name
                fields.append("company_name")
            if name != "CrmExpenseRecord" and not record.company_business_info:
                record.company_business_info = {
                    "companyName": entity.company_name, "taxNumber": entity.tax_number,
                    "bankName": entity.bank_name, "bankAccount": entity.bank_account,
                    "address": entity.address, "phone": entity.phone,
                }
                fields.append("company_business_info")
            if fields:
                record.save(using=alias, update_fields=fields)


class Migration(migrations.Migration):
    dependencies = [("crm_api", "0071_single_customer_name")]
    operations = [
        migrations.RunPython(retain_business_snapshots, migrations.RunPython.noop),
        *[
            operation
            for name in ("crminvoiceapplication", "crmpaymentrecord", "crmexpenserecord")
            for operation in (
                migrations.AlterField(
                    model_name=name, name="company_entity",
                    field=models.BigIntegerField(null=True, blank=True, db_index=True, db_column="company_entity_id"),
                ),
                migrations.RenameField(model_name=name, old_name="company_entity", new_name="company_entity_id"),
                migrations.AlterField(
                    model_name=name, name="company_entity_id",
                    field=models.BigIntegerField(null=True, blank=True, db_index=True),
                ),
            )
        ],
        migrations.RenameModel(old_name="CrmCompanyEntity", new_name="LegacyCompanyEntity"),
    ]
