from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0043_crmcontract_workflow_split_products"),
    ]

    operations = [
        migrations.AddField(
            model_name="crmprocurementuserrule",
            name="preferred_provinces",
            field=models.JSONField(blank=True, default=list),
        ),
    ]
