from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0028_clear_auto_imported_contracts"),
    ]

    operations = [
        migrations.AddField(
            model_name="crmcustomer",
            name="full_name",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
        migrations.AddField(
            model_name="crmcustomer",
            name="tax_number",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.AddField(
            model_name="crmcustomer",
            name="bank_name",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
        migrations.AddField(
            model_name="crmcustomer",
            name="bank_account",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.AddField(
            model_name="crmcustomer",
            name="business_address",
            field=models.TextField(blank=True, default=""),
        ),
        migrations.AddField(
            model_name="crmcustomer",
            name="business_phone",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
    ]
