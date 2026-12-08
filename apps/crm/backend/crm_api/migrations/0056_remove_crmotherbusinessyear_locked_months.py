from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0055_crmopportunity_signing_customer"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="crmotherbusinessyear",
            name="locked_months",
        ),
    ]
