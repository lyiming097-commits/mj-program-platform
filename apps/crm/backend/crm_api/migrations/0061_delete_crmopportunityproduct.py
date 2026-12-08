from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0060_work_log_submission"),
    ]

    operations = [
        migrations.DeleteModel(
            name="CrmOpportunityProduct",
        ),
    ]
