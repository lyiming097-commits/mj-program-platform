from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0014_other_business_contributors"),
    ]

    operations = [
        migrations.AddField(
            model_name="crmopportunity",
            name="contract_signing_date",
            field=models.CharField(blank=True, default="", max_length=32),
        ),
    ]
