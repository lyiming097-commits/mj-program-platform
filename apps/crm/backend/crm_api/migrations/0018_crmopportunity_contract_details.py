from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0017_crmopportunity_auxiliary_expenses"),
    ]

    operations = [
        migrations.AddField(
            model_name="crmopportunity",
            name="contract_details",
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
