from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0011_opportunity_status"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="crmopportunity",
            name="party_info",
        ),
    ]
