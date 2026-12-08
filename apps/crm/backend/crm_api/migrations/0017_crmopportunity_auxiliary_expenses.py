from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0016_crmopportunity_contract_type_signing_company"),
    ]

    operations = [
        migrations.AddField(
            model_name="crmopportunity",
            name="auxiliary_expenses",
            field=models.JSONField(blank=True, default=list),
        ),
    ]
