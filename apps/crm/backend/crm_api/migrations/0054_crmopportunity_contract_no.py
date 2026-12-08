from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0053_rename_opportunity_stage_labels"),
    ]

    operations = [
        migrations.AddField(
            model_name="crmopportunity",
            name="contract_no",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
    ]
