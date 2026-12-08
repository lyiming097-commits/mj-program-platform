from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0015_crmopportunity_contract_signing_date"),
    ]

    operations = [
        migrations.AddField(
            model_name="crmopportunity",
            name="contract_type",
            field=models.CharField(blank=True, default="", max_length=32),
        ),
        migrations.AddField(
            model_name="crmopportunity",
            name="signing_company",
            field=models.CharField(blank=True, default="", max_length=32),
        ),
    ]
